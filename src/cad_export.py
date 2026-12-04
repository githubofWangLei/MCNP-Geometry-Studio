"""Validated analytic STEP export with explicit source/material metadata."""
import json,hashlib
from pathlib import Path
import numpy as np
from analytic_cad import Converter,CadError,contains,solids,volume,transform,boolean,plane_negative,pnt

def verify_shape(model,cid,shape,bounds,checkpoint=lambda:None):
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.gp import gp_Pnt,gp_Vec
    lo=np.asarray(bounds[::2]);hi=np.asarray(bounds[1::2]);b=model.instance_bounds.get(cid)
    if b is not None:lo=np.maximum(lo,b[0]);hi=np.minimum(hi,b[1])
    if np.any(lo>=hi):return dict(points=0,mismatches=0)
    points=list(np.random.default_rng(3400+cid).uniform(lo,hi,(256,3)))
    face_it=TopExp_Explorer(shape,TopAbs_FACE);delta=max(1e-7,float(np.min(hi-lo))*1e-6)
    while face_it.More():
        checkpoint();surface=BRepAdaptor_Surface(TopoDS.Face_s(face_it.Current()))
        u0,u1,v0,v1=surface.FirstUParameter(),surface.LastUParameter(),surface.FirstVParameter(),surface.LastVParameter()
        if np.isfinite([u0,u1,v0,v1]).all():
            for f,g in ((.31,.43),(.57,.67),(.79,.23)):
                try:
                    p=gp_Pnt();a=gp_Vec();b=gp_Vec();surface.D1(u0+(u1-u0)*f,v0+(v1-v0)*g,p,a,b)
                    normal=np.cross([a.X(),a.Y(),a.Z()],[b.X(),b.Y(),b.Z()]);length=np.linalg.norm(normal)
                    if length:
                        p=np.array([p.X(),p.Y(),p.Z()]);points.extend([p+normal/length*delta,p-normal/length*delta])
                except Exception:pass
        face_it.Next()
    points=np.array(points);domain=np.all((points>=np.asarray(bounds[::2]))&(points<=np.asarray(bounds[1::2])),axis=1)
    expected=model.evaluate(cid,points)&domain;actual=contains(shape,points,1e-9)
    mismatches=np.flatnonzero(expected!=actual)
    if len(mismatches):
        error=CadError(f'栅元 {cid} 的 CAD/原始 CSG 空间归属不一致：{len(mismatches)}/{len(points)}；未导出')
        error.samples=points[mismatches];error.expected=expected[mismatches];error.actual=actual[mismatches];raise error
    return dict(points=len(points),mismatches=0)

def export_step(path,source,bounds,records,clips=(),checkpoint=lambda:None,progress=lambda *a:None,assembly_bounds=None):
    from advanced import Model
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString,TCollection_HAsciiString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool,XCAFDoc_ColorGen
    from OCP.Quantity import Quantity_Color,Quantity_TOC_sRGB
    from OCP.TDataStd import TDataStd_Name
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    model=Model(source,checkpoint=checkpoint,view_bounds=assembly_bounds);converter=Converter(model,bounds,checkpoint)
    doc=TDocStd_Document(TCollection_ExtendedString('MDTV-XCAF'));shapes=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors=XCAFDoc_DocumentTool.ColorTool_s(doc.Main());materials=XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    rows=[];failures=[]
    from material_cards import material_records
    material_text={r['id']:r['card'] for r in material_records(source) if r['kind']=='m'}
    for i,record in enumerate(records):
        checkpoint();cid=record['id'];progress(int(90*i/max(1,len(records))),f'解析 CAD 实体 {i+1}/{len(records)} · 栅元 {cid}')
        try:
            cell=model.scene[cid]
            if record.get('source_cell',cell.source)!=cell.source or record.get('path',cell.path)!=cell.path:raise CadError('实例装配路径不一致，未导出错误对象')
            if cell.error:raise CadError(cell.error)
            shape=converter.convert(cid);validation=verify_shape(model,cid,shape,bounds,checkpoint)
            if not solids(shape):
                from empty_proof import prove_empty
                if not prove_empty(model,cid,np.array(bounds[::2]),np.array(bounds[1::2]),checkpoint):raise CadError('实体为空但尚不能证明原始 CSG 为空，未静默省略')
                rows.append(dict(id=cid,source_cell=cell.source,material=cell.material,status='proven_empty',**validation));continue
            original_volume=volume(shape);matrix=np.asarray(record.get('matrix',np.eye(4)))
            shape=transform(shape,matrix[:3,:3],matrix[:3,3])
            for axis,position,invert in clips:
                normal=np.eye(3)[axis]*(-1 if not invert else 1)
                shape=boolean(shape,plane_negative(normal,-position*normal[axis]),'and')
            export_volume=volume(shape)
            if not solids(shape):
                rows.append(dict(id=cid,source_cell=cell.source,material=cell.material,status='clipped_empty',**validation));continue
            label=shapes.AddShape(transform(shape,np.eye(3)*10,np.zeros(3)),False)
            name=f'Cell {cell.source} | Instance {cid} | M{cell.material} | rho={cell.density or "0"} | {cell.path}'
            TDataStd_Name.Set_s(label,TCollection_ExtendedString(name))
            color=record.get('color','#e5e5e5');rgb=[int(color.lstrip('#')[j:j+2],16)/255 for j in (0,2,4)]
            colors.SetColor(label,Quantity_Color(*rgb,Quantity_TOC_sRGB),XCAFDoc_ColorGen)
            from geometry import number
            density=number(cell.density) if cell.density else 0.;unit='g/cm^3' if density<=0 else 'atom/(barn cm)'
            description=material_text.get(cell.material,'vacuum' if not cell.material else 'material card absent')+f' | MCNP rho={cell.density or "0"} | {abs(density):.15g} {unit}'
            # XDE's numeric STEP density field is mass density only. Preserve
            # atomic number density verbatim rather than mislabeling it as mass.
            materials.SetMaterial(label,TCollection_HAsciiString(f'M{cell.material}'),TCollection_HAsciiString(description),abs(density) if density<0 else 0.,TCollection_HAsciiString(unit),TCollection_HAsciiString('mass density'))
            rows.append(dict(id=cid,source_cell=cell.source,material=cell.material,density=cell.density,unit=unit,color=color,path=cell.path,
                             source_volume_cm3=original_volume,export_volume_cm3=export_volume,solids=len(solids(shape)),status='converted',**validation))
        except InterruptedError:raise
        except Exception as exc:failures.append(dict(id=cid,error=str(exc)))
    report=dict(format='analytic STEP B-rep',source_sha256=hashlib.sha256(source.encode()).hexdigest(),bounds_cm=list(bounds),units='mm',
                requested=len(records),objects=sum(r['status']=='converted' for r in rows),cells=rows,failures=failures,passed=not failures)
    if failures:
        Path(str(path)+'.report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        raise CadError('存在无法可靠转换的栅元，STEP 未生成：'+'；'.join(f'{r["id"]}: {r["error"]}' for r in failures[:4]))
    if not report['objects']:raise CadError('所选范围没有非空 CAD 实体')
    checkpoint();progress(94,'写入实体、材料和颜色…')
    writer=STEPCAFControl_Writer();writer.SetColorMode(True);writer.SetNameMode(True);writer.SetMaterialMode(True)
    Interface_Static.SetCVal_s('write.step.schema','AP242DIS');Interface_Static.SetCVal_s('write.step.unit','MM')
    if not writer.Transfer(doc):raise CadError('STEP 转换失败')
    # OCCT 7.9 emits incorrect exponents for its material density derived unit.
    # Correct the typed STEP model before serialization: g^1 cm^-3.
    from OCP.StepBasic import StepBasic_DerivedUnitElement,StepBasic_SiUnitAndMassUnit,StepBasic_SiUnitAndLengthUnit
    step_model=writer.Writer().Model()
    for i in range(1,step_model.NbEntities()+1):
        entity=step_model.Value(i)
        if isinstance(entity,StepBasic_DerivedUnitElement):
            if isinstance(entity.Unit(),StepBasic_SiUnitAndMassUnit):entity.SetExponent(1.)
            elif isinstance(entity.Unit(),StepBasic_SiUnitAndLengthUnit):entity.SetExponent(-3.)
    if writer.Write(str(path))!=IFSelect_RetDone:raise CadError('STEP 写入失败')
    checkpoint();progress(98,'回读 STEP 并检查实体体积…')
    from OCP.STEPControl import STEPControl_Reader
    reader=STEPControl_Reader()
    if reader.ReadFile(str(path))!=IFSelect_RetDone or not reader.TransferRoots():raise CadError('STEP 回读失败')
    expected=sum(r.get('export_volume_cm3',0) for r in rows if r['status']=='converted')*1000
    actual=volume(reader.OneShape())
    if abs(actual-expected)>max(1e-5,expected*1e-6):raise CadError(f'STEP 回读体积不一致：{expected} / {actual} mm³')
    # Check each root separately: total volume alone can conceal a missing small
    # cell next to a large one. Also verify its source/material label and color.
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TDF import TDF_LabelSequence
    from OCP.XCAFDoc import XCAFDoc_ColorSurf
    imported=TDocStd_Document(TCollection_ExtendedString('MDTV-XCAF'));extended=STEPCAFControl_Reader()
    if extended.ReadFile(str(path))!=IFSelect_RetDone or not extended.Transfer(imported):raise CadError('STEP 材料/颜色回读失败')
    shape_tool=XCAFDoc_DocumentTool.ShapeTool_s(imported.Main());color_tool=XCAFDoc_DocumentTool.ColorTool_s(imported.Main())
    labels=TDF_LabelSequence();shape_tool.GetFreeShapes(labels)
    expected_rows={r['id']:r for r in rows if r['status']=='converted'};readback=[]
    import re
    for i in range(1,labels.Length()+1):
        checkpoint();label=labels.Value(i);name=TDataStd_Name()
        if not label.FindAttribute(TDataStd_Name.GetID_s(),name):raise CadError('STEP 缺少栅元标识')
        text=name.Get().ToExtString();match=re.search(r'Instance (\d+) \| M(\d+)',text)
        if not match or int(match[1]) not in expected_rows:raise CadError('STEP 栅元映射回读不一致')
        row=expected_rows.pop(int(match[1]));shape=shape_tool.GetShape_s(label);v=volume(shape);target=row['export_volume_cm3']*1000
        if int(match[2])!=row['material'] or f'rho={row["density"] or "0"} |' not in text:raise CadError('STEP 材料或密度回读不一致')
        if abs(v-target)>max(1e-5,target*1e-6) or len(solids(shape))!=row['solids']:raise CadError(f'栅元 {row["id"]} 的 STEP 实体回读不一致')
        color=Quantity_Color();found=color_tool.GetColor(shape,XCAFDoc_ColorSurf,color) or color_tool.GetColor(shape,XCAFDoc_ColorGen,color)
        rgb=[int(row['color'].lstrip('#')[j:j+2],16)/255 for j in (0,2,4)]
        if not found or not np.allclose(color.Values(Quantity_TOC_sRGB),rgb,rtol=0,atol=1e-6):raise CadError(f'栅元 {row["id"]} 的颜色回读不一致')
        readback.append(dict(id=row['id'],material=row['material'],volume_mm3=v,solids=len(solids(shape)),color_verified=True))
    if expected_rows:raise CadError('STEP 回读缺少栅元')
    report['readback_cells']=readback
    report.update(readback_volume_mm3=actual,expected_volume_mm3=expected,readback_solids=len(solids(reader.OneShape())))
    Path(str(path)+'.report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');return report
