"""Preserve the assembly that assigned instance IDs to a portable snapshot."""
import hashlib

import numpy as np


def _scene_identity(model):
    digest = hashlib.sha256()
    for cid, item in model.scene.items():
        digest.update(f'{cid}\t{item.source}\t{item.path}\n'.encode('utf-8'))
    return digest.hexdigest()


def capture_assembly(model):
    return dict(assembly_version=model.assembly_version, assembly_prune=model.prune,
                assembly_view_bounds=None if model.view_bounds is None else list(model.view_bounds),
                assembly_identity=_scene_identity(model))


def restore_assembly(state, model_type, checkpoint):
    version = state.get('assembly_version', 0)
    if type(version) is not int or not 0 <= version <= 51:
        raise ValueError('state 装配版本不受支持')
    has_window = 'assembly_view_bounds' in state
    has_identity = 'assembly_identity' in state
    if has_window != has_identity or (version == 51 and not has_identity):
        raise ValueError('state 缺少原始装配范围或装配身份')
    bounds = state.get('assembly_view_bounds', state['bounds'])
    if bounds is not None:
        bounds = np.asarray(bounds, dtype=float)
        if bounds.shape != (6,) or not np.isfinite(bounds).all() or np.any(bounds[::2] >= bounds[1::2]):
            raise ValueError('state 原始装配范围无效')
        bounds = bounds.tolist()
    prune = state.get('assembly_prune', version >= 28)
    if type(prune) is not bool:
        raise ValueError('state 装配裁剪标记无效')

    model = model_type(state['source'], prune=prune, view_bounds=bounds,
                       checkpoint=checkpoint, assembly_version=version)
    if has_identity and _scene_identity(model) != state['assembly_identity']:
        raise ValueError('state 栅元编号与装配身份不匹配，无法确定存档网格的归属')
    if not has_window and getattr(model, 'assembly_used_window', False):
        raise ValueError('旧 state 的隐式晶格依赖原始装配范围，存档仅有重建范围。'
                         '无法确认网格所属的晶格位置；请用原版本查看此快照，或重新打开输入文件。')

    model.snapshot_notes = []
    if version < 51:
        if any(meta.get('lattice') and meta.get('lattice_ranges') is None for meta in model.meta.values()):
            model.snapshot_notes.append('旧 state 已按原晶格枚举恢复网格及编号；重新打开输入文件可使用新版晶格放置。')
        if any(surface.kind == 'arb' for surface in model.surfaces.values()):
            model.snapshot_notes.append('旧 state 的 ARB 网格按存档原样恢复。含未使用顶点的 ARB 在旧版可能重建错误，'
                                        '请重新打开输入文件并重建后核对形状和体积。')
    return model
