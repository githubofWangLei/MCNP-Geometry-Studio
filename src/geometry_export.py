"""Streaming mesh exports. MCNP centimetres become CAD millimetres."""
import os, json, hashlib, struct, tempfile
from pathlib import Path
import numpy as np

from studio_runtime.cancellation import TaskCancelled

class ExportCancelled(TaskCancelled): pass

def _checkpoint(cancel):
    if cancel(): raise ExportCancelled('已取消导出')

def _arrays(mesh):
    if not mesh.is_all_triangles: mesh=mesh.triangulate()
    points=np.asarray(mesh.points,dtype=np.float64)*10.0
    faces=np.asarray(mesh.faces).reshape(-1,4)[:,1:]
    if not len(faces) or not np.isfinite(points).all(): raise ValueError('几何为空或包含无效坐标')
    return points,faces

def _json_array(file, array, cancel):
    file.write('[')
    for start in range(0,len(array),4096):
        _checkpoint(cancel)
        if start:file.write(',')
        file.write(json.dumps(array[start:start+4096].tolist(),separators=(',',':'))[1:-1])
    file.write(']')

def export_geometry(path,kind,records,source='',cancel=lambda:False,progress=lambda value,text:None):
    """records contain immutable mesh references, colors and original MCNP metadata.
    All formats preserve the supplied tessellation, including open clipping edges.
    An interrupted write never replaces the destination.
    """
    path=Path(path);kind=kind.lower()
    if kind in ('vtk','vtp','ply'):
        if not records:raise ValueError('没有可导出的几何')
        from mesh_exchange import export_mesh
        return export_mesh(path,kind,records,cancel,progress)
    if kind not in ('stl','step','mcsp'):raise ValueError('未知导出格式')
    if not records:raise ValueError('没有可导出的几何')
    count=sum(r['mesh'].n_cells for r in records)
    if kind=='stl' and count>0xffffffff:raise ValueError('STL 三角面数量超过格式上限')
    descriptor,temp=tempfile.mkstemp(prefix='.'+path.name+'.',suffix='.tmp',dir=path.parent)
    os.close(descriptor)
    report={'format':kind,'units':'mm','representation':'sampled_surface_mesh','objects':len(records),
            'triangles':0,'degenerate_triangles_ignored':0,'skipped_empty_cells':[],'sourceSha256':hashlib.sha256(source.encode('utf-8')).hexdigest(),
            'note':'分面几何。启用剖切时保留已生成的切口面，开放曲面保留边界。'}
    try:
        with open(temp,'wb' if kind=='stl' else 'w',**({} if kind=='stl' else {'encoding':'utf-8','newline':'\n'})) as f:
            if kind=='stl':
                f.write(b'MCNP Geometry Studio; units=mm'.ljust(80,b' '));f.write(struct.pack('<I',0))
            elif kind=='mcsp':
                head={'format':'MonteCarloStudio','version':2,'units':'mm','representation':'cad_surface_preview',
                      'source':'MCNP Geometry Studio','sourceSha256':report['sourceSha256'],'stepBase64':'',
                      'meshSizeMm':0,'materials':[],'vacuumTetrahedra':[],
                      'audit':{'producer':'MCNP Geometry Studio','representation':'sampled_surface_mesh',
                               'mcnpSource':source,'note':report['note'],
                               'cells':[{k:v for k,v in r.items() if k!='mesh'} for r in records]}}
                f.write(json.dumps(head,ensure_ascii=False,separators=(',',':'))[:-1]+',"nodes":[')
            else:
                step=_Step(f)
                step.header()
            bounds=np.array([np.inf,np.inf,np.inf,-np.inf,-np.inf,-np.inf]);offset=0;solid_rows=[];products=[]
            for index,r in enumerate(records):
                _checkpoint(cancel);progress(int(index*95/len(records)),f'导出 {index+1}/{len(records)} · 栅元 {r["id"]}')
                points,faces=_arrays(r['mesh'])
                if kind=='step':
                    keep=np.empty(len(faces),dtype=bool)
                    for start in range(0,len(faces),8192):
                        _checkpoint(cancel);vertices=points[faces[start:start+8192]]
                        normal=np.cross(vertices[:,1]-vertices[:,0],vertices[:,2]-vertices[:,0])
                        keep[start:start+8192]=np.any(normal!=0,axis=1)
                    removed=int(len(faces)-np.count_nonzero(keep));report['degenerate_triangles_ignored']+=removed
                    if removed:faces=faces[keep]
                    if not len(faces):report['skipped_empty_cells'].append(r['id']);continue
                report['triangles']+=len(faces)
                bounds[:3]=np.minimum(bounds[:3],points.min(axis=0));bounds[3:]=np.maximum(bounds[3:],points.max(axis=0))
                if kind=='stl':
                    dtype=np.dtype([('normal','<f4',(3,)),('vertices','<f4',(3,3)),('attr','<u2')])
                    for start in range(0,len(faces),8192):
                        _checkpoint(cancel);vertices=points[faces[start:start+8192]]
                        normals=np.cross(vertices[:,1]-vertices[:,0],vertices[:,2]-vertices[:,0])
                        length=np.linalg.norm(normals,axis=1);normals/=np.maximum(length[:,None],1e-30)
                        data=np.zeros(len(vertices),dtype=dtype);data['normal']=normals;data['vertices']=vertices;f.write(data.tobytes())
                elif kind=='mcsp':
                    if offset:f.write(',')
                    # Strip only the outer brackets, keeping streaming memory bounded.
                    for start in range(0,len(points),4096):
                        _checkpoint(cancel)
                        if start:f.write(',')
                        f.write(json.dumps(points[start:start+4096].tolist(),separators=(',',':'))[1:-1])
                    solid_rows.append((r,offset,len(faces)));offset+=len(points)
                else:products.append(step.body(points,faces,r,cancel))
            report['objects']-=len(report['skipped_empty_cells'])
            if not report['objects']:raise ValueError('所选几何没有有效表面')
            if kind=='stl':f.seek(80);f.write(struct.pack('<I',report['triangles']))
            elif kind=='mcsp':
                f.write('],"solids":[')
                for i,(r,offset,n) in enumerate(solid_rows):
                    _checkpoint(cancel)
                    if i:f.write(',')
                    info={'name':f'Cell {r["id"]} / M{r["material"]} / {r.get("path","")}',
                          'sourceId':int(r['id']),'material':-1,'visible':r.get('visible',True),'color':r['color'],
                          'cadVolumeMm3':0,'diagnostic':f'MCNP surface preview; material M{r["material"]}; density {r.get("density")}',
                          'isVolume':bool(r['mesh'].n_open_edges==0),'tetrahedra':[]}
                    f.write(json.dumps(info,ensure_ascii=False,separators=(',',':'))[:-1]+',"surfaceTriangles":')
                    faces=np.asarray(r['mesh'].triangulate().faces).reshape(-1,4)[:,1:]
                    f.write('[')
                    for start in range(0,len(faces),4096):
                        _checkpoint(cancel)
                        if start:f.write(',')
                        f.write(json.dumps((faces[start:start+4096]+offset).tolist(),separators=(',',':'))[1:-1])
                    f.write(']}')
                f.write('],"worldBounds":'+json.dumps(bounds.tolist())+'}')
            else:step.footer(products)
            _checkpoint(cancel)
        os.replace(temp,path)
        progress(100,f'导出完成：{path.name}')
        return report
    finally:
        if os.path.exists(temp):os.unlink(temp)

class _Step:
    """ISO 10303-21 faceted boundary/shell geometry, millimetres (AP214)."""
    def __init__(self,file):self.file=file;self.next=1
    def entity(self,value):
        n=self.next;self.next+=1;self.file.write(f'#{n}={value};\n');return n
    def header(self):
        self.file.write("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('MCNP sampled faceted geometry; units mm'),'2;1');\nFILE_NAME('geometry.step','',('MCNP Geometry Studio'),(''),'MCNP Geometry Studio','','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\n")
        self.app=self.entity("APPLICATION_CONTEXT('automotive design')")
        self.entity(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{self.app})")
        self.product_context=self.entity(f"PRODUCT_CONTEXT('',#{self.app},'mechanical')")
        self.definition_context=self.entity(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{self.app},'design')")
        units=self.entity('(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))')
        angle=self.entity('(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))')
        solid=self.entity('(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())')
        tolerance=self.entity(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-6),#{units},'distance_accuracy_value','')")
        self.context=self.entity(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{tolerance})) GLOBAL_UNIT_ASSIGNED_CONTEXT((#{units},#{angle},#{solid})) REPRESENTATION_CONTEXT('',''))")
    def body(self,points,faces,record,cancel):
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        start=self.next
        for i,p in enumerate(points):
            if i%4096==0:_checkpoint(cancel)
            self.entity("CARTESIAN_POINT('',("+','.join(format(float(x),'.16E') for x in p)+'))')
        # Partition disjoint components so no STEP shell contains unrelated pieces.
        graph=coo_matrix((np.ones(len(faces)*3,dtype=np.uint8),
            (faces.ravel(),faces[:,[1,2,0]].ravel())),shape=(len(points),len(points))).tocsr()
        _,labels=connected_components(graph,directed=False)
        groups=labels[faces[:,0]];shells=[]
        for group in np.unique(groups):
            _checkpoint(cancel);part=faces[groups==group];refs=[]
            for i,t in enumerate(part):
                if i%2048==0:_checkpoint(cancel)
                loop=self.entity("POLY_LOOP('',("+','.join('#'+str(start+int(v)) for v in t)+'))')
                bound=self.entity(f"FACE_OUTER_BOUND('',#{loop},.T.)")
                a,b,c=points[t]
                normal=np.cross(b-a,c-a);length=np.linalg.norm(normal)
                if length==0:raise ValueError('STEP cannot export a degenerate triangle')
                normal/=length;direction=(b-a)/np.linalg.norm(b-a)
                nref=self.entity("DIRECTION('',("+','.join(format(float(x),'.16E') for x in normal)+'))')
                xref=self.entity("DIRECTION('',("+','.join(format(float(x),'.16E') for x in direction)+'))')
                axis=self.entity(f"AXIS2_PLACEMENT_3D('',#{start+int(t[0])},#{nref},#{xref})")
                plane=self.entity(f"PLANE('',#{axis})")
                refs.append(self.entity(f"FACE_SURFACE('',(#{bound}),#{plane},.T.)"))
            edges=np.sort(np.vstack([part[:,[0,1]],part[:,[1,2]],part[:,[2,0]]]),axis=1)
            _,counts=np.unique(edges,axis=0,return_counts=True);closed=bool(np.all(counts==2))
            shell=self.entity(("CLOSED_SHELL" if closed else "OPEN_SHELL")+"('',("+','.join('#'+str(x) for x in refs)+'))')
            shells.append(shell)
        name=f'Cell {record["id"]} M{record["material"]}'
        # Shell model preserves cavities, disconnected parts and clipped open surfaces.
        item=self.entity("SHELL_BASED_SURFACE_MODEL('"+name+"',("+','.join('#'+str(x) for x in shells)+'))')
        representation=self.entity(f"MANIFOLD_SURFACE_SHAPE_REPRESENTATION('{name}',(#{item}),#{self.context})")
        product=self.entity(f"PRODUCT('{name}','{name}','sampled MCNP geometry',(#{self.product_context}))")
        formation=self.entity(f"PRODUCT_DEFINITION_FORMATION('','',#{product})")
        definition=self.entity(f"PRODUCT_DEFINITION('design','',#{formation},#{self.definition_context})")
        shape=self.entity(f"PRODUCT_DEFINITION_SHAPE('','',#{definition})")
        self.entity(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{representation})")
        return representation
    def footer(self,products):self.file.write('ENDSEC;\nEND-ISO-10303-21;\n')
