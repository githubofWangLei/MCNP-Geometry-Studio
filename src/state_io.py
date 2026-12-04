"""Portable geometry state: JSON and VTP data, never executable/pickled objects."""
import json,os,re,tempfile,zipfile
from pathlib import Path
import numpy as np
import pyvista as pv
from studio_runtime.tasks import BackgroundTask
from studio_runtime.cancellation import TaskCancelled
from studio_runtime.mesh_io import encode, decode
from advanced import Model


class StateCancelled(TaskCancelled):pass


class StateWorker(BackgroundTask):
    error_message='state 读写失败'
    cancel_exception=StateCancelled

    def __init__(self,path,state=None,meshes=None):
        super().__init__();self.path=Path(path);self.state=state;self.meshes=meshes
        self.saving=state is not None

    def execute(self):
        if self.saving:self.write_state()
        else:self.read_state()

    def write_state(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,temporary=tempfile.mkstemp(prefix='.mcnp-state-',suffix='.part',dir=self.path.parent)
        os.close(fd)
        try:
            with tempfile.TemporaryDirectory(prefix='mcnp-state-') as folder:
                block=Path(folder)/'block.vtp'
                with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as archive:
                    archive.writestr('state.json',json.dumps({'format':'MCNPGeometryState','version':1,
                        'scene':self.state,'mesh_ids':list(self.meshes)},ensure_ascii=False))
                    total=len(self.meshes)
                    for i,(cid,mesh) in enumerate(self.meshes.items()):
                        self.checkpoint();encode(mesh,block,compression_level=5)
                        self.checkpoint();archive.write(block,f'geometry/{cid}.vtp')
                        if i%20==0:self.stage.emit(2+int(95*(i+1)/max(total,1)),f'正在保存 state 几何 {i+1}/{total}…')
            self.checkpoint();os.replace(temporary,self.path)
            self.result={'saved_path':str(self.path)}
        finally:
            if os.path.exists(temporary):os.unlink(temporary)

    def read_state(self):
        with zipfile.ZipFile(self.path,'r') as archive:
            info=archive.getinfo('state.json')
            if info.file_size>128*1024*1024:raise ValueError('state 描述文件过大')
            metadata=json.loads(archive.read(info).decode('utf-8'))
            if metadata.get('format')!='MCNPGeometryState' or metadata.get('version')!=1:
                raise ValueError('不支持的 state 文件格式或版本')
            state=metadata['scene'];self.validate(state)
            self.stage.emit(1,'正在恢复 state 栅元信息（不重建几何）…')
            from state_assembly import restore_assembly
            model=restore_assembly(state, Model, self.checkpoint);self.checkpoint()
            ids=metadata['mesh_ids']
            if len(ids)!=len(set(ids)) or not all(type(cid) is int and cid in model.scene for cid in ids):
                raise ValueError('state 网格编号无效')
            for cid in ids:
                if model.scene[cid].error:
                    raise ValueError(f'state 网格 {cid} 对应的栅元无法解析：{model.scene[cid].error}')
            if not all(int(k) in model.scene for k in state['transforms']) or not all(int(k) in model.scene for k in state['visible']):
                raise ValueError('state 栅元引用无效')
            if any(i.file_size>8*1024**3 for i in archive.infolist()):raise ValueError('state 单个网格超过 8 GiB')
            from mesh_residency import MeshResidency
            residency=MeshResidency()
            meshes={}
            with tempfile.TemporaryDirectory(prefix='mcnp-state-') as folder:
                block=Path(folder)/'block.vtp'
                for i,cid in enumerate(ids):
                    self.checkpoint()
                    with archive.open(f'geometry/{cid}.vtp') as reader,block.open('wb') as target:
                        while chunk:=reader.read(1024*1024):
                            self.checkpoint();target.write(chunk)
                    self.checkpoint();mesh=decode(block);self.checkpoint()
                    if not isinstance(mesh,pv.PolyData) or not mesh.n_points:raise ValueError(f'栅元 {cid} 的网格无效')
                    if 'mcnp_instance_id' in mesh.field_data:
                        label=np.asarray(mesh.field_data['mcnp_instance_id']).ravel()
                        if label.size!=1 or label[0]!=cid:
                            raise ValueError(f'state 网格 {cid} 的内嵌实例编号与索引不一致')
                    mesh.field_data['mcnp_instance_id']=[cid]
                    residency.add(meshes,cid,mesh,self.checkpoint)
                    if i%20==0:self.stage.emit(5+int(85*(i+1)/max(len(ids),1)),f'正在恢复 state 几何 {i+1}/{len(ids)}…')
            self.checkpoint()
            self.result=dict(model=model,bounds=state['bounds'],meshes=meshes,
                done=set(state.get('empty_ids',[]))|set(meshes),truncated=set(state.get('truncated',[])),
                logs=[*getattr(model,'snapshot_notes',[]),f'从 state 恢复 {len(meshes)} 个已生成网格；没有调用几何重建。'],scene_state=state)

    @staticmethod
    def validate(state):
        from ruler_settings import read_range
        read_range(state.get('view_guides',{}))
        if not isinstance(state['source'],str) or not state['source'].strip():raise ValueError('state 输入为空')
        bounds=state['bounds']
        if len(bounds)!=6 or not np.all(np.isfinite(bounds)) or any(bounds[i]>=bounds[i+1] for i in (0,2,4)):
            raise ValueError('state 几何范围无效')
        if not 24<=int(state['resolution'])<=180:raise ValueError('state 分辨率无效')
        if type(state.get('adaptive_enabled',True)) is not bool:raise ValueError('state 自适应开关无效')
        for matrix in state['transforms'].values():
            if np.asarray(matrix).shape!=(4,4) or not np.all(np.isfinite(matrix)):raise ValueError('state 变换无效')
        if np.asarray(state['camera']).shape!=(3,3) or not np.all(np.isfinite(state['camera'])):raise ValueError('state 视角无效')
        if not 0<=state.get('opacity',1)<=1:raise ValueError('state 透明度无效')
        if not isinstance(state.get('editor_source',state['source']),str):raise ValueError('state 编辑文本无效')
        if type(state.get('input_visible',True)) is not bool or type(state.get('editor_dirty',False)) is not bool:
            raise ValueError('state 窗口或编辑状态无效')
        if type(state.get('lower_tab',0)) is not int or not 0<=state.get('lower_tab',0)<=3:raise ValueError('state 页面无效')
        section=state.get('section_settings',{})
        if section.get('axis',1) not in (0,1,2) or not np.isfinite(section.get('position',0)) or type(section.get('follow',True)) is not bool:
            raise ValueError('state 二维剖面设置无效')
        pending=state.get('pending_bounds',bounds)
        if len(pending)!=6 or not np.all(np.isfinite(pending)):raise ValueError('state 编辑范围无效')
        if not 24<=int(state.get('pending_resolution',state['resolution']))<=180:raise ValueError('state 编辑精度无效')
        if not isinstance(state['visible'],list) or not all(isinstance(k,str) for k in state['visible']):raise ValueError('state 可见栅元无效')
        for key,color in state.get('material_colors',{}).items():
            int(key)
            if not isinstance(color,str) or re.fullmatch(r'#[0-9a-fA-F]{6}',color) is None:raise ValueError('state 材料颜色无效')
        scale=state.get('view_guides',{}).get('parallel_scale',1)
        if not np.isfinite(scale) or scale<=0:raise ValueError('state 视角比例无效')
        if len(state.get('clip_xyz',[]))!=3:raise ValueError('state 剖切参数无效')
        for enabled,value,reverse in state.get('clip_xyz',[]):
            if not np.isfinite(value):raise ValueError('state 剖切位置无效')
        legacy=state.get('clip',[False,0,0,False])
        if len(legacy)!=4 or legacy[1] not in (0,1,2) or not np.isfinite(legacy[2]):raise ValueError('state 剖切参数无效')
