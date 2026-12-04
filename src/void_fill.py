"""Algebraic vacuum complements; never infer vacuum from a display mesh."""
import re,textwrap
import numpy as np
from advanced import Model
from mcnp_syntax import scan_cards

MARKER='c MGS automatic vacuum'

def generate(source,bounds,checkpoint=lambda:None):
    bounds=np.asarray(bounds,float)
    if bounds.shape!=(6,) or not np.isfinite(bounds).all() or np.any(bounds[::2]>=bounds[1::2]):raise ValueError('补真空需要明确的有限范围（cm）')
    if MARKER in source:raise ValueError('工作输入已含自动补真空卡；如需重新生成，请先撤销上次补真空。')
    model=Model(source,checkpoint=checkpoint,view_bounds=bounds.tolist())
    if model.diagnostics or any(c.error for c in model.cells.values()):raise ValueError('输入尚有解析错误，请先修正；不能把未识别的几何空间当作真空。')
    _,cards=scan_cards(source);lines=source.splitlines(keepends=True)
    sections={i:[r for r in cards if r[0]==i] for i in (0,1,2)}
    if not sections[1]:raise ValueError('输入缺少曲面段')
    def after_section(section):
        start=sections[section][-1][1]-1
        for i in range(start,len(lines)):
            if not lines[i].strip():return i
        return len(lines)
    cell_at=after_section(0);surface_at=after_section(1)
    if cell_at>=sections[1][0][1]-1:raise ValueError('无法确定栅元与曲面段分隔位置')
    sid=max(int(k) for k in model.surfaces)+1;next_surface=sid+1;cid=max(model.cells)+1;generated=[];new_cards=[];extra_surfaces=[];coverage={};skipped=[]
    plane_ids={}
    def lattice_footprint(cell_id):
        nonlocal next_surface
        from lattice import ordered_planes,placements
        meta=model.meta[cell_id];planes=ordered_planes(model,cell_id);parts=[];matrices=[]
        for index,translation,target,_ in placements(model,cell_id,(bounds[::2],bounds[1::2]),meta['cellmatrix']):
            checkpoint()
            if target==0 and target!=meta['u']:continue
            matrix=meta['cellmatrix']@translation;matrices.append(matrix);refs=[]
            for row in planes:
                normal=matrix[:3,:3]@row[:3];d=row[3]-normal@matrix[:3,3];key=tuple(normal)+(float(d),)
                if key not in plane_ids:
                    plane_ids[key]=next_surface
                    extra_surfaces.append(f'{next_surface} p '+' '.join(format(v,'.17g') for v in [*normal,-d])+'\n');next_surface+=1
                refs.append('-'+str(plane_ids[key]))
            parts.append('('+' '.join(refs)+')')
        return ('#('+' : '.join(parts)+')') if parts else '',matrices
    for universe,ids in sorted(model.universes.items()):
        checkpoint()
        infinite=[i for i in ids if model.meta[i].get('lattice') and model.meta[i]['lattice_ranges'] is None]
        if infinite:
            # A complete implicit lattice tiles the whole local space. Its gaps
            # are in the filled child universe, never outside the base tile.
            if any(model.meta[i]['lattice_entries'][0][0]==0 and model.meta[i]['u']!=0 for i in infinite):raise ValueError('无限晶格的空 FILL=0 项需要先指定有效填充 universe；未生成可能重叠的真空。')
            skipped.append(dict(universe=universe,reason='无限晶格覆盖此 universe；只补其子 universe 内部空隙'));continue
        # The complement of each cell includes TRCL; fill envelopes are kept.
        # Gaps inside filled universes are completed independently in that universe.
        terms=[];coverage[universe]=[]
        for i in ids:
            if model.meta[i].get('lattice'):
                term,matrices=lattice_footprint(i)
                if term:terms.append(term)
                coverage[universe].extend((i,m) for m in matrices)
            else:terms.append('#'+str(i));coverage[universe].append((i,model.meta[i]['cellmatrix']))
        expression=(' -'+str(sid) if universe==0 else '')+' '+' '.join(terms)
        if not terms and universe:
            # Entire local space as an explicit tautology; clipped by parents.
            if not extra_surfaces:extra_surfaces.append(f'{next_surface} px 0\n');next_surface+=1
            tautology=next_surface-1;expression=f' ({tautology}:-{tautology})'
        card=f'{cid} 0{expression}'+(f' u={universe}' if universe else '')+' imp:n=1'
        if len(card.split())>9000:raise ValueError(f'universe {universe} 的补集超过 MCNP 单卡容量；未截断栅元列表。')
        new_cards.append(f'{MARKER} universe={universe} cell={cid}\n'+textwrap.fill(card,width=78,subsequent_indent='     ',break_long_words=False,break_on_hyphens=False)+'\n')
        generated.append(dict(cell=cid,universe=universe,material=0,excluded_cells=list(ids)));cid+=1
    surface=(f'{MARKER} finite root envelope, cm\n{sid} rpp '+' '.join(format(v,'.17g') for v in bounds)+'\n') if any(r['universe']==0 for r in generated) else ''
    surface+=''.join(extra_surfaces)
    # Reverse insertion keeps every pre-existing byte of card text intact.
    if surface_at==len(lines) and lines and not lines[-1].endswith(('\n','\r')):lines[-1]+='\n'
    lines[surface_at:surface_at]=[surface]
    lines[cell_at:cell_at]=new_cards
    updated=''.join(lines);check=Model(updated,checkpoint=checkpoint,view_bounds=bounds.tolist())
    if check.diagnostics:raise ValueError('补真空后的输入验证未通过：'+'；'.join(check.diagnostics[:5]))
    for key,old in model.cells.items():
        new=check.cells[key]
        if (old.tree,old.material,old.density,old.parameters)!=(new.tree,new.material,new.density,new.parameters):raise ValueError('原栅元发生非预期变化，补真空已撤销')
    # Independent predicate check in each local universe, including TRCL.
    rng=np.random.default_rng(3407);checked=0
    for item in generated:
        checkpoint();points=rng.uniform(bounds[::2],bounds[1::2],(512,3));covered=np.zeros(len(points),bool)
        for old_id,matrix in coverage[item['universe']]:
            local=(points-matrix[:3,3])@matrix[:3,:3]
            covered|=model.raw_evaluate(old_id,local)
        filled=check.raw_evaluate(item['cell'],points)
        if np.any(filled!=~covered):raise ValueError(f'universe {item["universe"]} 的补集验证不一致，未应用')
        checked+=len(points)
    return dict(source=updated,generated=generated,surface=sid,bounds=bounds.tolist(),checked_points=checked,skipped_universes=skipped,
                note='原有栅元和材料不变；根 universe 仅补有限范围内的空隙，子 universe 按父容器裁剪；现有真空也计入排除区域。未保存原文件。')
