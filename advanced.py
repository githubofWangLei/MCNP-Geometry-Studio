"""Extended MCNP geometry and universe instantiation; no input execution."""
import re
from dataclasses import dataclass, replace
from collections import defaultdict, Counter
import numpy as np
from threadpoolctl import threadpool_limits
from geometry import Model as BasicModel, Surface, Cell, GeometryError, number, COUNTS, build_mesh as basic_mesh


def logical_cards(text):
    from mcnp_syntax import scan_cards
    return group_cards(scan_cards(text)[1])


def group_cards(records):
    cards=[[],[],[]]
    for sec,_,card in records:cards[sec].append(card)
    return cards


def transform_values(values, angular=False):
    from mcnp_syntax import expand_numbers
    tokens=expand_numbers(values,None)
    if not 3<=len(tokens)<=13:raise GeometryError('变换需要位移、可选方向余弦和 M 参数')
    m=np.eye(4);m[:3,3]=[0. if x is None else number(str(x)) for x in tokens[:3]]
    entries=tokens[3:12]+[None]*max(0,12-len(tokens));known=np.array([x is not None for x in entries]).reshape(3,3)
    raw=np.array([number(str(x)) if x is not None else np.nan for x in entries]).reshape(3,3)
    if angular:raw=np.cos(np.radians(raw))
    def complete(matrix,mask):
        rows=np.flatnonzero(mask.all(axis=1))
        if len(rows)>=2:
            result=matrix.copy();i,j=rows[:2];a=result[i]/np.linalg.norm(result[i]);b=result[j]-a*(result[j]@a);b/=np.linalg.norm(b);k=3-i-j
            result[i]=a;result[j]=b;result[k]=np.cross(a,b)*(1 if (i,j,k) in [(0,1,2),(1,2,0),(2,0,1)] else -1)
            return result
        if len(rows)==1 and mask.sum()==3:
            i=rows[0];axis=matrix[i]/np.linalg.norm(matrix[i]);u=np.eye(3)[np.argmin(np.abs(axis))];u-=axis*(u@axis);u/=np.linalg.norm(u)
            result=np.empty((3,3));result[i]=axis;result[(i+1)%3]=u;result[(i+2)%3]=np.cross(axis,u);return result
        return None
    if not known.any():raw=np.eye(3)
    elif not known.all():
        result=complete(raw,known)
        if result is None:
            transposed=complete(raw.T,known.T);result=None if transposed is None else transposed.T
        if result is None:
            rows=np.flatnonzero(known.all(axis=1));cols=np.flatnonzero(known.all(axis=0))
            if len(rows)==1 and len(cols)==1 and known.sum()==5:
                i,j=rows[0],cols[0];r=raw[i];c=raw[:,j];a=raw[i,j];length=np.sqrt(max(0,1-a*a))
                if length<1e-8:raise GeometryError('五方向余弦的公共分量绝对值必须小于 1')
                e=np.eye(3);u=(r-a*e[j])/length;v=(e[i]-a*c)/length
                result=np.column_stack([c,v,np.cross(c,v)])@np.column_stack([e[j],u,np.cross(e[j],u)]).T
        if result is None or not np.allclose(result[known],raw[known],atol=2e-3):raise GeometryError('省略方向余弦必须组成一条/两条完整方向向量，或一行一列')
        raw=result
    if not np.isfinite(raw).all() or not np.allclose(raw.T@raw,np.eye(3),atol=2e-3):raise GeometryError('旋转方向余弦不正交或方向向量无效')
    u,_,v=np.linalg.svd(raw);m[:3,:3]=(u@v).T
    if len(tokens)==13:
        sign=1 if tokens[12] is None else number(str(tokens[12]))
        if sign not in (-1,1):raise GeometryError('变换 M 参数必须为 ±1')
        if sign==-1:m[:3,3]=-m[:3,:3]@m[:3,3]
    return m


@dataclass
class ExtendedSurface:
    kind:str
    values:list
    transform:object=None
    def field(self,xyz):
        if self.transform is not None:
            xyz=(xyz-self.transform[:3,3])@self.transform[:3,:3]
        k,v=self.kind,self.values
        from macrobody import KINDS,facets
        if k in KINDS or k=='rpp':
            parts=facets(k,v)
            if not parts:raise GeometryError('宏体没有有限边界')
            return np.maximum.reduce([ExtendedSurface(kind,values).field(xyz) for kind,values in parts])
        if k.startswith('k'):
            axis='xyz'.index(k[-1]);center=np.zeros(3)
            if '/' in k:center=np.array(v[:3]);t2=v[3];sheet=v[4] if len(v)>4 else 0
            else:center[axis]=v[0];t2=v[1];sheet=v[2] if len(v)>2 else 0
            q=xyz-center;t=q[:,axis];rad=np.sum(np.delete(q,axis,axis=1)**2,axis=1)
            f=rad-t2*t*t
            if sheet:f=np.where(t*sheet>=0,f,np.abs(f)+1)
            return f
        if k in ('tx','ty','tz'):
            q=xyz-np.array(v[:3]);axis='xyz'.index(k[-1]);ax=q[:,axis]
            rho=np.linalg.norm(np.delete(q,axis,axis=1),axis=1)
            return (ax/v[4])**2+((rho-v[3])/v[5])**2-1
        if k=='sq':
            a,b,c,d,e,f,g,x,y,z=v;q=xyz-np.array([x,y,z])
            return np.sum(q*q*np.array([a,b,c])+2*q*np.array([d,e,f]),axis=1)+g
        return Surface(k,v).field(xyz)


@dataclass
class Instance:
    id:int
    source:int
    material:int
    density:str
    expression:str
    tree:object
    error:str
    parameters:str
    chain:tuple
    path:str


class Model(BasicModel):
    def __init__(self,text,prune=True,checkpoint=None,view_bounds=None,*,assembly_version=51):
        import time
        parse_started=time.perf_counter()
        from mcnp_syntax import scan_cards,resolve_like
        self.source=text;self._checkpoint=checkpoint or (lambda:None);self.prune=prune;self.view_bounds=view_bounds
        self.assembly_version=assembly_version
        title,records=scan_cards(text)
        self.cards=group_cards(records);self.tr={};self.meta={};self.instances={}
        for card in self.cards[2]:
            t=card.split()
            if re.fullmatch(r'\*?tr\d+',t[0],re.I):
                self.tr[int(re.search(r'\d+',t[0])[0])]=transform_values(t[1:],t[0].startswith('*'))
        self._parsed_cards=resolve_like(records)
        super().__init__(text, parsed=(title, self._parsed_cards))
        self.universes=defaultdict(list)
        for cid in self.cells:self.universes[self.meta[cid]['u']].append(cid)
        self.scene={};self._next=max(self.cells)+1
        from scene_planner import assemble
        assembly_started=time.perf_counter()
        assemble(self,prune)
        self.parse_timings=dict(text_parse_seconds=assembly_started-parse_started,assembly_seconds=time.perf_counter()-assembly_started)
        self.stats={'cell_cards':len(self.cells),'surface_cards':getattr(self,'defined_surface_count',len(self.surfaces)),
                    'universes':len(self.universes),'instances':len(self.scene),
                    'surface_types':dict(Counter(s.kind for s in self.surfaces.values())),
                    'diagnostics':self.diagnostics,**self.assembly_stats}

    def read_cell(self,card):
        from mcnp_syntax import PARAM
        card=PARAM.sub(lambda m:m.group()+'=' if not card[m.end():].lstrip().startswith('=') else m.group(),card)
        super().read_cell(card)
        cid=int(card.split()[0]);c=self.cells[cid];params=c.parameters
        u=re.search(r'(?i)\bu\s*=\s*([+-]?\d+)',params)
        fill=re.search(r'(?i)(\*?)fill\s*=\s*(\d+)(?:\s*\(([^)]*)\))?',params)
        meta={'u':abs(int(u[1])) if u else 0,'fill':int(fill[2]) if fill else None,'matrix':np.eye(4),'cellmatrix':np.eye(4)}
        if c.error.startswith('暂不支持 U/FILL/LAT/TRCL'):c.error=''
        meta['negative_u']=bool(u and int(u[1])<0)
        if re.search(r'(?i)\blat\s*=',params):c.error='LAT 晶格尚不支持'
        try:
            if fill and fill[3]:
                vals=fill[3].split();meta['matrix']=self.tr[int(vals[0])] if len(vals)==1 else transform_values(vals,bool(fill[1]))
            tr=re.search(r'(?i)(\*?)trcl\s*=\s*(?:\(([^)]*)\)|(\d+))',params)
            if tr:meta['cellmatrix']=self.tr[int(tr[3])] if tr[3] else transform_values(tr[2].split(),bool(tr[1]))
        except (ValueError,KeyError) as e:c.error='栅元变换错误: '+str(e)
        if meta['fill']==0:meta['fill']=None
        self.meta[cid]=meta
        if re.search(r'(?i)\blat\s*=',params):
            from lattice import read_lattice
            try:read_lattice(self,cid)
            except (ValueError,KeyError) as error:c.error='晶格定义错误：'+str(error)

    def finish_cards(self):
        from mcnp_syntax import expand_numbers,parameters
        order=list(self.cells)
        # Geometry parameters may be supplied as cell-ordered data cards.
        for card in self.cards[2]:
            t=card.split();key=t[0].lower()
            if key not in ('u','fill','lat','trcl'):continue
            values=expand_numbers(t[1:],None)
            if len(values)>len(self.cells):self.diagnostics.append(f'{key.upper()} 数据卡多于栅元卡数');continue
            for cid,value in zip(order,values):
                if value is None:continue
                cell=self.cells[cid];params=parameters(cell.parameters)
                if key in params:self.diagnostics.append(f'栅元 {cid} 的 {key.upper()} 同时在栅元卡和数据卡定义');continue
                self.read_cell_after_data(cid,key,str(value))
        self.cells={cid:self.cells[cid] for cid in order}
        self.defined_surface_count=len(self.surfaces)
        refs=set()
        def visit(t):
            if not t:return
            if t[0]=='surface':refs.add(int(abs(t[1])))
            elif t[0] in ('and','or'):visit(t[1]);visit(t[2])
            elif t[0]=='not':visit(t[1])
        for cell in self.cells.values():visit(cell.tree)
        for ref in refs:
            if ref in self.surfaces or ref<1000:continue
            source,base=divmod(ref,1000)
            if source in self.meta and base in self.surfaces:
                matrix=self.meta[source]['cellmatrix'];surface=self.surfaces[base]
                if not np.array_equal(matrix,np.eye(4)):
                    self.surfaces[ref]=ExtendedSurface(surface.kind,surface.values,matrix@(surface.transform if surface.transform is not None else np.eye(4)))
        from macrobody import install_facets
        install_facets(self)

    def read_cell_after_data(self,cid,key,value):
        cell=self.cells.pop(cid);self.meta.pop(cid,None)
        card=f'{cid} {cell.material} '+(cell.density+' ' if cell.material else '')+cell.expression+' '+cell.parameters+f' {key}={value}'
        self.read_cell(card)

    def read_surface(self,card):
        t=card.split();sid=int(t[0].lstrip('*+'));index=1;matrix=None
        if re.fullmatch(r'[+-]?\d+',t[index]):
            tid=int(t[index]);index+=1
            # Negative numbers select periodic partners, not coordinate transforms.
            if tid>0:
                if tid not in self.tr:raise GeometryError(f'曲面 {sid} 缺少变换 TR{tid}')
                matrix=self.tr[tid]
        from mcnp_syntax import expand_numbers
        from macrobody import KINDS,facets
        k=t[index].lower();v=[number(str(x)) for x in expand_numbers(t[index+1:])]
        if k=='p' and len(v)==9:
            points=np.array(v).reshape(3,3);normal=np.cross(points[1]-points[0],points[2]-points[0])
            if np.linalg.norm(normal)==0:raise GeometryError('P 三点不能共线')
            normal/=np.linalg.norm(normal);distance=float(normal@points[0])
            # MCNP's three-point plane sense is independent of point ordering.
            if distance<0 or (distance==0 and next(x for x in normal[::-1] if x!=0)<0):normal=-normal;distance=-distance
            v=[*normal,distance]
        if k=='sph':k='s'
        if k=='rec' and len(v)==10:
            direction=np.cross(v[3:6],v[6:9]);length=np.linalg.norm(direction)
            if not length or v[9]<=0:raise GeometryError('REC 方向或短轴半径无效')
            v=v[:9]+list(direction/length*v[9])
        valid=False
        if k in KINDS:
            valid=len(v) in KINDS[k]
            if valid:facets(k,v)
        elif k in COUNTS:valid=len(v)==COUNTS[k]
        elif k in ('kx','ky','kz'):valid=len(v) in (2,3)
        elif k in ('k/x','k/y','k/z'):valid=len(v) in (4,5)
        elif k in ('tx','ty','tz'):valid=len(v)==6 and v[4]>0 and v[5]>0
        elif k=='sq':valid=len(v)==10
        elif k in ('x','y','z') and len(v) in (2,4,6) and len(set(v[::2]))==1:
            k='p'+k;v=[v[0]];valid=True
        elif k in ('x','y','z') and len(v)==6:
            axis='xyz'.index(k);coordinates=np.array(v[::2]);radii=np.array(v[1::2])
            coefficients=np.linalg.solve(np.c_[coordinates**2,coordinates,np.ones(3)],radii**2)
            q=np.eye(3);q[axis,axis]=-coefficients[0];linear=np.zeros(3);linear[axis]=-coefficients[1]
            from macrobody import quad
            k,v=quad(q,linear,-coefficients[2]);valid=True
        elif k in ('x','y','z') and len(v)==4:
            a,r1,b,r2=v;axis='xyz'.index(k)
            if a==b:
                k='p';n=np.eye(3)[axis];v=[*n,a]
            elif r1==r2:k='c'+k;v=[r1]
            else:
                slope=(r2-r1)/(b-a);vertex=a-r1/slope
                k='k'+k;v=[vertex,slope*slope,1 if (a+b)/2>vertex else -1]
            valid=True
        if not valid or not np.all(np.isfinite(v)):raise GeometryError(f'曲面 {sid}: 不支持 {k} 或参数错误')
        if sid<=0:raise GeometryError('曲面编号必须为正整数')
        if k=='rpp' and any(v[i]>v[i+1] for i in (0,2,4)):raise GeometryError('RPP 上下界顺序错误')
        if k in ('s','so','sx','sy','sz','cx','cy','cz','c/x','c/y','c/z') and v[-1]<=0:raise GeometryError('半径必须大于零')
        if k=='rcc' and (np.linalg.norm(v[3:6])==0 or v[6]<=0):raise GeometryError('RCC 高度和半径必须大于零')
        if k=='trc' and (min(v[6:])<0 or max(v[6:])==0):raise GeometryError('TRC 半径不能为负或同时为零')
        if k=='p' and np.linalg.norm(v[:3])==0:raise GeometryError('平面法向量不能为零')
        if sid in self.surfaces:raise GeometryError(f'重复曲面 {sid}')
        self.surfaces[sid]=ExtendedSurface(k,v,matrix)

    def expand(self,u,ancestors,world,path,seen):
        if u in seen:raise GeometryError(f'宇宙 FILL 循环 {seen} -> {u}')
        if u not in self.universes:raise GeometryError(f'FILL 指向不存在的宇宙 {u}')
        for cid in self.universes[u]:
            c=self.cells[cid];meta=self.meta[cid];local=world@meta['cellmatrix'];chain=ancestors+((cid,local),)
            if meta['fill'] is not None:
                if c.error:self.diagnostics.append(f'填充容器 {cid}: {c.error}');continue
                self.expand(meta['fill'],chain,local@meta['matrix'],path+(cid,),seen+(u,))
            else:
                key=cid if not ancestors else self._next
                if ancestors:self._next+=1
                item=Instance(key,cid,c.material,c.density,c.expression,c.tree,c.error,c.parameters,chain,' / '.join(map(str,path+(cid,))))
                self.scene[key]=item
                if ancestors:self.instances[key]=item

    def evaluate(self,cid,points,stack=()):
        if cid in getattr(self,'scene',{}):
            mask=np.ones(len(points),bool)
            for source,m in self.scene[cid].chain:
                ids=np.flatnonzero(mask)
                if not len(ids):break
                local=(points[ids]-m[:3,3])@m[:3,:3]
                mask[ids]=self.raw_evaluate(source,local,stack)
            return mask
        return self.raw_evaluate(cid,points,stack)

    def raw_evaluate(self,cid,points,stack=()):
        if cid in stack:raise GeometryError('栅元补集存在循环引用')
        if cid not in self.cells:raise GeometryError(f'缺少栅元 {cid}')
        c=self.cells[cid]
        if c.error:raise GeometryError(c.error)
        def ev(t):
            op=t[0]
            if op=='surface':
                if abs(t[1]) not in self.surfaces:raise GeometryError(f'缺少曲面 {abs(t[1])}')
                f=self.surfaces[abs(t[1])].field(points)
                return f>=0 if t[1]>0 else f<0
            if op=='cellnot':
                matrix=self.meta[t[1]]['cellmatrix']
                return ~self.raw_evaluate(t[1],(points-matrix[:3,3])@matrix[:3,:3],stack+(cid,))
            if op=='not':return ~ev(t[1])
            return ev(t[1]) & ev(t[2]) if op=='and' else ev(t[1]) | ev(t[2])
        return ev(c.tree)

    def default_bounds(self,progress=None):
        from automatic_bounds import default_bounds
        return default_bounds(self,progress)


def plane(surface):
    k,v=surface.kind,surface.values
    if k in ('px','py','pz'):n=np.eye(3)['xyz'.index(k[1])];d=v[0]
    elif k=='p':n=np.array(v[:3]);d=v[3]
    else:return None
    if surface.transform is not None:
        m=surface.transform;n=m[:3,:3]@n;d=d+n@m[:3,3]
    return np.r_[n,-d]


def positive_constraints(model,tree):
    """Necessary plane constraints, also through disjunctions by intersection."""
    op=tree[0]
    if op=='surface':return {tree[1]}
    if op=='and':return positive_constraints(model,tree[1])|positive_constraints(model,tree[2])
    if op=='or':return positive_constraints(model,tree[1])&positive_constraints(model,tree[2])
    return set()


def necessary_halfspaces(surface,ref):
    p=plane(surface)
    if p is not None:return [p*(-1 if ref>0 else 1)],True
    if ref>0 and surface.kind=='gq':
        return necessary_halfspaces(ExtendedSurface('gq',[-value for value in surface.values],surface.transform),-1)
    if ref>0:return [],False
    from macrobody import KINDS,facets
    if surface.kind in KINDS:
        parts=facets(surface.kind,surface.values);hs=[];exact=True
        for kind,values in parts:
            rows,is_plane=necessary_halfspaces(ExtendedSurface(kind,values,surface.transform),-1);hs.extend(rows);exact &= is_plane
        return hs,exact
    k,v=surface.kind,surface.values;lo=np.full(3,-np.inf);hi=np.full(3,np.inf)
    if k in ('kx','ky','kz','k/x','k/y','k/z'):
        axis='xyz'.index(k[-1]);origin=np.zeros(3)
        if '/' in k:origin=np.array(v[:3]);slope=v[3];sheet=v[4] if len(v)>4 else 0
        else:origin[axis]=v[0];slope=v[1];sheet=v[2] if len(v)>2 else 0
        if sheet and slope>=0:
            # Circular single-sheet cone inside its circumscribed square pyramid.
            direction=1 if sheet>0 else -1;rows=[]
            normals=[-direction*np.eye(3)[axis]]
            for a in range(3):
                if a!=axis:
                    normals.extend(sign*np.eye(3)[a]-np.sqrt(slope)*direction*np.eye(3)[axis] for sign in (-1,1))
            for n in normals:
                d=-n@origin
                if surface.transform is not None:
                    m=surface.transform;n=m[:3,:3]@n;d-=n@m[:3,3]
                rows.append(np.r_[n,d])
            return rows,False
    if k=='gq':
        a,b,c,d,e,f,g,h,j,constant=v
        matrix=np.array([[a,d/2,f/2],[d/2,b,e/2],[f/2,e/2,c]])
        linear=np.array([g,h,j]);eigen,basis=np.linalg.eigh(matrix)
        tolerance=max(np.max(np.abs(eigen)),1.)*1e-10
        positive=eigen>tolerance
        if np.min(eigen)>=-tolerance and np.any(positive):
            axes=basis[:,positive];weights=eigen[positive]
            projected=axes@(axes.T@linear);center=-.5*axes@((axes.T@linear)/weights)
            approx=(axes*weights)@axes.T
            # Conservative guard for near-zero eigenvalues / rounded exported coefficients.
            radius_limit=1e8
            guard=np.linalg.norm(matrix-approx,2)*radius_limit**2+np.linalg.norm(linear-projected)*radius_limit
            level=-(constant+linear@center+center@approx@center)+guard
            if level>0 and np.linalg.norm(center)<1e7:
                rank=len(weights)
                directions=[np.eye(rank)[i]*sign for i in range(rank) for sign in [-1,1]]
                if rank==2:directions=[np.array([np.cos(t),np.sin(t)]) for t in np.linspace(0,2*np.pi,32,endpoint=False)]
                hs=[]
                for direction in directions:
                    n=axes@direction;distance=n@center+np.sqrt(level*np.sum(direction*direction/weights))
                    if surface.transform is not None:
                        transform=surface.transform;n=transform[:3,:3]@n;distance+=n@transform[:3,3]
                    hs.append(np.r_[n,-distance])
                return hs,False
    if k in ('so','s','sx','sy','sz'):
        c=np.zeros(3)
        if k=='s':c=np.array(v[:3])
        elif k!='so':c['xyz'.index(k[1])]=v[0]
        lo=c-v[-1];hi=c+v[-1]
    elif k in ('cx','cy','cz','c/x','c/y','c/z'):
        axes=[a for a in range(3) if a!='xyz'.index(k[-1])]
        center=v[:2] if '/' in k else [0,0]
        for a,c in zip(axes,center):lo[a]=c-v[-1];hi[a]=c+v[-1]
    elif k in ('tx','ty','tz'):
        a='xyz'.index(k[-1]);extent=np.full(3,abs(v[3])+v[5]);extent[a]=v[4]
        lo=np.array(v[:3])-extent;hi=np.array(v[:3])+extent
    elif k=='rpp':
        lo=np.array(v[::2],float);hi=np.array(v[1::2],float);infinite=lo==hi;lo[infinite]=-np.inf;hi[infinite]=np.inf
    elif k=='rcc':
        start=np.array(v[:3]);h=np.array(v[3:6]);axis=h/np.linalg.norm(h)
        radial=v[6]*np.sqrt(np.maximum(0,1-axis*axis))
        lo=np.minimum(start,start+h)-radial;hi=np.maximum(start,start+h)+radial
    hs=[]
    for a in range(3):
        for bound,sign in [(lo[a],-1),(hi[a],1)]:
            if not np.isfinite(bound):continue
            n=np.eye(3)[a]*sign;d=-bound*sign
            if surface.transform is not None:
                m=surface.transform;n=m[:3,:3]@n;d-=n@m[:3,3]
            hs.append(np.r_[n,d])
    return hs,k=='rpp'


def local_domain(model,cid,bounds,windowed=False):
    from linear_program import linprog
    item=model.scene[cid];hs=[];all_planes=True
    extra={}
    def window_planes(ref,transform):
        if not windowed:return ()
        key=(ref,transform.tobytes())
        if key not in extra:
            from windowed_geometry import quadric_planes
            extra[key]=quadric_planes(model.surfaces[abs(ref)],ref,transform,bounds)
        return extra[key]
    for source,m in item.chain:
        tree=model.cells[source].tree
        refs=positive_constraints(model,tree)
        def convex(t):return t[0]=='surface' or (t[0]=='and' and convex(t[1]) and convex(t[2]))
        all_planes &= convex(tree)
        for ref in refs:
            hs.extend(window_planes(ref,m))
            planes,is_plane=necessary_halfspaces(model.surfaces[abs(ref)],ref)
            all_planes &= is_plane
            for p in planes:
                n=m[:3,:3]@p[:3];d=p[3]-n@m[:3,3]
                norm=np.linalg.norm(n)
                if norm:hs.append(np.r_[n,d]/norm)
    lo=np.array(bounds[::2],float);hi=np.array(bounds[1::2],float)
    for i in range(3):
        n=np.eye(3)[i];hs.extend([np.r_[n,-hi[i]],np.r_[-n,lo[i]]])
    hs=np.array(hs)
    # Axis-aligned halfspaces have a direct exact intersection, including very thin walls.
    if all_planes and np.all(np.count_nonzero(hs[:,:3],axis=1)==1):
        for row in hs:
            axis=int(np.argmax(np.abs(row[:3])));value=-row[3]/row[axis]
            if row[axis]>0:hi[axis]=min(hi[axis],value)
            else:lo[axis]=max(lo[axis],value)
        if np.any(lo>=hi):return None,False,None
        import itertools
        vertices=np.array(list(itertools.product(*zip(lo,hi))))
        return (lo,hi),True,vertices
    # Interior sphere both detects empty regions and provides a stable QHull seed.
    result=linprog([0,0,0,-1],A_ub=np.c_[hs[:,:3],np.ones(len(hs))],b_ub=-hs[:,3],bounds=[(None,None)]*3+[(0,None)],method='highs')
    if not result.success or result.x[3]<=0:return None,False,None
    if all_planes:
        from scipy.spatial import HalfspaceIntersection
        center=result.x[:3]
        if result.x[3]<1e-7:
            radius=result.x[3]
            shifted=np.column_stack((hs[:,:3],(hs[:,:3]@center+hs[:,3])/radius))
            vertices=HalfspaceIntersection(shifted,np.zeros(3)).intersections*radius+center
        else:
            vertices=HalfspaceIntersection(hs,center).intersections
        return (vertices.min(0),vertices.max(0)),True,vertices
    for axis in range(3):
        objective=np.eye(3)[axis]
        for sign in (1,-1):
            r=linprog(objective*sign,A_ub=hs[:,:3],b_ub=-hs[:,3],bounds=[(None,None)]*3,method='highs')
            if r.success:
                if sign==1:lo[axis]=r.x[axis]
                else:hi[axis]=r.x[axis]
    # Bound individual union branches instead of dropping every non-common constraint.
    def clauses(tree,neg=False):
        op=tree[0]
        if op=='not':
            if tree[1][0]=='surface':return [[tree[1][1] if neg else -tree[1][1]]]
            return [[]] # Subtractive complex regions cannot enlarge the enclosing positive region.
        if op=='surface':return [[-tree[1] if neg else tree[1]]]
        if op=='cellnot':return [[]] # A complement alone supplies no safe finite bound.
        left=clauses(tree[1],neg);right=clauses(tree[2],neg)
        if left is None or right is None:return None
        intersect=(op=='and')!=neg
        if intersect:
            if len(left)*len(right)>256:return None
            return [a+b for a in left for b in right]
        return left+right if len(left)+len(right)<=256 else None
    branches=[[]]
    for source,transform in item.chain:
        parts=clauses(model.cells[source].tree)
        if parts is None or len(branches)*len(parts)>256:branches=None;break
        new=[]
        for part in parts:
            constraints=[]
            for ref in part:
                constraints.extend(window_planes(ref,transform))
                planes,_=necessary_halfspaces(model.surfaces[abs(ref)],ref)
                for p in planes:
                    normal=transform[:3,:3]@p[:3];distance=p[3]-normal@transform[:3,3]
                    norm=np.linalg.norm(normal)
                    if norm:constraints.append(np.r_[normal,distance]/norm)
            new += [branch+constraints for branch in branches]
        branches=new
    if branches and len(branches)>1:
        boxes=[]
        for branch in branches:
            if not branch:boxes=[(lo,hi)];break
            constraints=np.array(branch);lower=lo.copy();upper=hi.copy();valid=True
            for axis in range(3):
                for sign in [1,-1]:
                    result=linprog(np.eye(3)[axis]*sign,A_ub=constraints[:,:3],b_ub=-constraints[:,3],bounds=list(zip(lo,hi)),method='highs')
                    if not result.success:
                        if result.status!=2:boxes.append((lo,hi))
                        valid=False;break
                    if sign==1:lower[axis]=result.x[axis]
                    else:upper[axis]=result.x[axis]
                if not valid:break
            if valid:boxes.append((lower,upper))
        if boxes:lo=np.min([box[0] for box in boxes],axis=0);hi=np.max([box[1] for box in boxes],axis=0)
    return (lo,hi),False,None


@threadpool_limits.wrap(limits=1,user_api='blas')
def build_mesh(model,cid,bounds,resolution):
    import pyvista as pv
    from meshing_runtime import checkpoint
    checkpoint()
    def linear(tree):
        if tree[0]=='and':return linear(tree[1]) and linear(tree[2])
        if tree[0]!='surface':return False
        surface=model.surfaces[abs(tree[1])]
        return surface.kind in ('px','py','pz','p') or (tree[1]<0 and surface.kind in ('rpp','box','wed','rhp','hex','arb'))
    if all(linear(model.cells[source].tree) for source,_ in model.scene[cid].chain):
        domain,exact,vertices=local_domain(model,cid,bounds)
        if domain is None:return pv.PolyData(),False
        if exact:
            from scipy.spatial import ConvexHull
            normalized=(vertices-vertices.min(0))/np.maximum(np.ptp(vertices,axis=0),1e-300);hull=ConvexHull(normalized);faces=hull.simplices.copy()
            a,b,c=normalized[faces].transpose(1,0,2)
            flip=np.einsum('ij,ij->i',np.cross(b-a,c-a),hull.equations[:,:3])<0
            faces[flip]=faces[flip][:,[0,2,1]]
            mesh=pv.PolyData(vertices,np.c_[np.full(len(faces),3),faces].ravel());lo,hi=domain
            return mesh,bool(np.any(lo<=np.array(bounds[::2])) or np.any(hi>=np.array(bounds[1::2])))
    if not hasattr(model,'_adaptive_strategy'):model._adaptive_strategy={}
    if getattr(model,'adaptive_enabled',False) and not getattr(model,'_oriented_sampling',False):
        from adaptive_mesh import sampling_frame,UnsupportedAdaptive
        import copy,json
        try:basis=sampling_frame(model,cid)
        except UnsupportedAdaptive:basis=None
        if basis is not None:
            proxy=copy.copy(model);proxy.scene={};proxy._oriented_sampling=True
            rotation=np.eye(4);rotation[:3,:3]=basis.T;item=model.scene[cid]
            proxy.scene[cid]=replace(item,chain=tuple((source,rotation@matrix) for source,matrix in item.chain))
            corners=np.array([[bounds[i],bounds[2+j],bounds[4+k]] for i in [0,1] for j in [0,1] for k in [0,1]])@basis
            rotated=[value for pair in zip(corners.min(0),corners.max(0)) for value in pair]
            mesh,cut=build_mesh(proxy,cid,rotated,resolution)
            if mesh.n_points:
                mesh.points=mesh.points@basis.T
                if np.any(mesh.points<np.array(bounds[::2])-1e-4) or np.any(mesh.points>np.array(bounds[1::2])+1e-4):
                    proxy=copy.copy(model);proxy._oriented_sampling=True
                    return build_mesh(proxy,cid,bounds,resolution)
                if 'adaptive_stats_json' in mesh.field_data:
                    stats=json.loads(mesh.field_data['adaptive_stats_json'][0]);stats['oriented_sampling']=True
                    mesh.field_data['adaptive_stats_json']=[json.dumps(stats)]
            return mesh,cut
    domain,exact,vertices=local_domain(model,cid,bounds)
    if domain is None:return pv.PolyData(),False
    lo,hi=domain
    if exact:
        from scipy.spatial import ConvexHull
        normalized=(vertices-vertices.min(0))/np.maximum(np.ptp(vertices,axis=0),1e-300)
        hull=ConvexHull(normalized);faces=hull.simplices.copy()
        a,b,c=normalized[faces].transpose(1,0,2)
        flip=np.einsum('ij,ij->i',np.cross(b-a,c-a),hull.equations[:,:3])<0
        faces[flip]=faces[flip][:,[0,2,1]]
        mesh=pv.PolyData(vertices,np.c_[np.full(len(faces),3),faces].ravel())
        cut=bool(np.any(lo<=np.array(bounds[::2])+1e-5) or np.any(hi>=np.array(bounds[1::2])-1e-5))
        return mesh,cut
    # Local sampling prevents thin cells vanishing inside a kilometre-scale global box.
    pad=np.maximum((hi-lo)*0.015,1e-4);lo-=pad;hi+=pad
    local_bounds=[v for pair in zip(lo,hi) for v in pair]
    if getattr(model,'adaptive_enabled',False):
        from adaptive_mesh import adaptive_mesh,UnsupportedAdaptive,ProvenEmpty,FieldProgram,feature_grid,tighten_interval_domain
        from scipy.spatial import QhullError
        import json,time
        begin=__import__('time').perf_counter()
        program=None;attempted_feature=False
        try:
            program=FieldProgram(model,cid,(lo+hi)/2)
            from planar_csg import planar_mesh
            direct=planar_mesh(program,lo,hi)
            if direct is not None:return direct
            local_bounds=tighten_interval_domain(program,local_bounds)
            program=FieldProgram(model,cid,(np.array(local_bounds[::2])+np.array(local_bounds[1::2]))/2)
            from direct_surfaces import analytic_tori,analytic_plane_clipped,analytic_ellipsoids
            ellipsoid=analytic_ellipsoids(program,np.array(local_bounds[::2]),np.array(local_bounds[1::2]),int(resolution))
            if ellipsoid is not None:return ellipsoid
            direct=analytic_tori(program,np.array(local_bounds[::2]),np.array(local_bounds[1::2]),int(resolution)) if program.nonlinear else analytic_plane_clipped(program,np.array(local_bounds[::2]),np.array(local_bounds[1::2]),int(resolution))
            if direct is not None:return direct
            extent=np.array(local_bounds[1::2])-np.array(local_bounds[::2])
            family=(len(program.nodes)//8,len(program.polys)//4,tuple(np.round(np.log2(np.sort(extent)/max(min(extent),1e-12))).astype(int)))
            if program.nonlinear or len(program.nodes)>80 or family in model._adaptive_strategy:
                attempted_feature=True;return feature_grid(program,local_bounds,int(resolution))
            mesh,cut=adaptive_mesh(model,cid,local_bounds,int(resolution))
            stats=json.loads(mesh.field_data['adaptive_stats_json'][0])
            if stats.get('estimated_min_wall') is not None and stats.get('budget_limited') and stats.get('triangles_over_error_target',0):
                raise UnsupportedAdaptive('薄壁八叉树达到预算且抽样误差超标，改用保留壁面位置的特征网格')
            return mesh,cut
        except ProvenEmpty:
            mesh=pv.PolyData();mesh.field_data['csg_empty_proof']=[1];return mesh,False
        except (UnsupportedAdaptive,QhullError) as error:
            reason=str(error).splitlines()[0][:240]
            if 'family' in locals():model._adaptive_strategy[family]='feature_grid'
        if program is not None and not attempted_feature:
            try:
                mesh,cut=feature_grid(program,local_bounds,int(resolution))
                stats=json.loads(mesh.field_data['adaptive_stats_json'][0]);stats['octree_fallback_reason']=reason
                mesh.field_data['adaptive_stats_json']=[json.dumps(stats)];return mesh,cut
            except (UnsupportedAdaptive,QhullError) as error:reason+='；'+str(error)
        mesh,cut=continuous_mesh(model,cid,local_bounds,int(resolution),compiled=True,program=program)
        mesh.field_data['adaptive_stats_json']=[json.dumps(dict(method='uniform_safety_fallback',reason=reason,resolution=resolution,seconds=time.perf_counter()-begin))]
        return mesh,cut
    return continuous_mesh(model,cid,local_bounds,int(resolution))


def continuous_mesh(model,cid,bounds,resolution,compiled=False,program=None):
    """Interpolate analytic CSG fields rather than voxel occupancy on flat faces."""
    import pyvista as pv
    from geometry import GeometryError
    n=int(resolution);lo=np.array(bounds[::2]);hi=np.array(bounds[1::2]);spacing=(hi-lo)/(n-1)
    def raw(source,points,stack=(),scope=()):
        if source in stack:raise GeometryError('栅元补集存在循环引用')
        cache_key=(source,scope)
        if cache_key in cell_cache:return cell_cache[cache_key]
        cell=model.cells[source]
        if cell.error:raise GeometryError(cell.error)
        def ev(tree):
            op=tree[0]
            if op=='surface':
                from surface_distance import distance_field
                sid=tree[1];key=(abs(sid),scope)
                if key not in leaf_cache:leaf_cache[key]=distance_field(model.surfaces[abs(sid)],points)
                return leaf_cache[key] if sid>0 else -leaf_cache[key]
            if op=='cellnot':
                matrix=model.meta[tree[1]]['cellmatrix'];shifted=(points-matrix[:3,3])@matrix[:3,:3]
                return -raw(tree[1],shifted,stack+(source,),scope+(tree[1],))
            if op=='not':return -ev(tree[1])
            left=ev(tree[1]);right=ev(tree[2])
            return np.minimum(left,right) if op=='and' else np.maximum(left,right)
        value=ev(cell.tree);cell_cache[cache_key]=value;return value
    x=np.linspace(lo[0],hi[0],n);y=np.linspace(lo[1],hi[1],n);z=np.linspace(lo[2],hi[2],n)
    values=np.empty((n,n,n),np.float32)
    if compiled and program is None:
        from adaptive_mesh import FieldProgram,UnsupportedAdaptive
        try:program=FieldProgram(model,cid,(lo+hi)/2)
        except UnsupportedAdaptive:pass
    for start in range(0,n,4):
        from meshing_runtime import checkpoint
        checkpoint()
        end=min(start+4,n);coords=np.meshgrid(x,y,z[start:end],indexing='ij')
        points=np.column_stack([c.ravel() for c in coords]);field=np.full(len(points),np.inf)
        if program is not None:field=program.values(points-program.origin)
        else:
            for source,matrix in model.scene[cid].chain:
                local=(points-matrix[:3,3])@matrix[:3,:3]
                sampled=np.empty(len(points))
                # Bound temporary memo tables for complex parent complements at high precision.
                for offset in range(0,len(points),4096):
                    leaf_cache={};cell_cache={}
                    sampled[offset:offset+4096]=raw(source,local[offset:offset+4096])
                field=np.minimum(field,sampled)
        values[:,:,start:end]=field.reshape(n,n,end-start)
    if not np.all(np.isfinite(values)):raise GeometryError('曲面场包含非有限数值，无法可靠重建')
    truncated=any(np.any(a>=0) for a in (values[0],values[-1],values[:,0],values[:,-1],values[:,:,0],values[:,:,-1]))
    outside=-max(float(np.max(np.abs(values))),1.)
    padded=np.pad(values,1,constant_values=outside)
    grid=pv.ImageData(dimensions=padded.shape,spacing=spacing,origin=lo-spacing)
    grid.point_data['csg_field']=padded.ravel(order='F')
    return grid.contour([0.],scalars='csg_field').triangulate(),truncated
