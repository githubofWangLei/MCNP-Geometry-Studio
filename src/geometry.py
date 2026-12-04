"""Strict MCNP CSG subset. Coordinates and dimensions are centimetres."""
from dataclasses import dataclass
import re
import numpy as np


class GeometryError(ValueError):
    pass


def number(s):
    s = s.lower().replace('d', 'e')
    if 'e' not in s:
        s = re.sub(r'(?<=\d)([+-]\d+)$', r'e\1', s)
    return float(s)


class Expression:
    def __init__(self, text):
        self.tokens = re.findall(r'[+-]?\d+(?:\.\d+)?|[:#()]|\S', text)
        self.i = 0
        self.tree = self.union()
        if self.i != len(self.tokens):
            raise GeometryError('无效的几何表达式: ' + text)

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def pop(self):
        t = self.peek()
        self.i += 1
        return t

    @staticmethod
    def combine(op,items):
        while len(items)>1:items=[(op,items[i],items[i+1]) if i+1<len(items) else items[i] for i in range(0,len(items),2)]
        return items[0]

    def union(self):
        items=[self.intersection()]
        while self.peek()==':':self.pop();items.append(self.intersection())
        return self.combine('or',items)

    def intersection(self):
        items=[self.atom()]
        while self.peek() is not None and self.peek() not in (':',')'):items.append(self.atom())
        return self.combine('and',items)

    def atom(self):
        t = self.pop()
        if t == '#':
            if self.peek() == '(':
                return ('not', self.atom())
            n = self.pop()
            if not n or not n.isdigit() or int(n) <= 0:
                raise GeometryError('# 后需要正栅元编号或括号')
            return ('cellnot', int(n))
        if t == '(':
            a = self.union()
            if self.pop() != ')':
                raise GeometryError('括号不匹配')
            return a
        if t and re.fullmatch(r'[+-]?\d+(?:\.\d+)?', t) and float(t):
            return ('surface', float(t) if '.' in t else int(t))
        raise GeometryError('几何表达式中的无效标记: ' + str(t))


COUNTS = {'px': 1, 'py': 1, 'pz': 1, 'p': 4, 'so': 1, 's': 4,
          'sx': 2, 'sy': 2, 'sz': 2, 'cx': 1, 'cy': 1, 'cz': 1,
          'c/x': 3, 'c/y': 3, 'c/z': 3, 'rpp': 6, 'rcc': 7, 'gq': 10}


@dataclass
class Surface:
    kind: str
    values: list

    def field(self, xyz):
        x, y, z = xyz.T
        k, v = self.kind, self.values
        if k in ('px', 'py', 'pz'):
            return xyz[:, 'xyz'.index(k[1])] - v[0]
        if k == 'p':
            return xyz @ np.array(v[:3]) - v[3]
        if k in ('so', 's', 'sx', 'sy', 'sz'):
            center = np.zeros(3)
            if k == 's':
                center = np.array(v[:3])
            elif k != 'so':
                center['xyz'.index(k[1])] = v[0]
            return np.sum((xyz-center)**2, axis=1) - v[-1]**2
        if k in ('cx', 'cy', 'cz', 'c/x', 'c/y', 'c/z'):
            axis = 'xyz'.index(k[-1])
            q = xyz[:, [i for i in range(3) if i != axis]]
            center = np.array(v[:2]) if '/' in k else np.zeros(2)
            return np.sum((q-center)**2, axis=1) - v[-1]**2
        if k == 'rpp':
            return np.maximum.reduce([v[0]-x, x-v[1], v[2]-y, y-v[3], v[4]-z, z-v[5]])
        if k == 'rcc':
            h = np.array(v[3:6]); length = np.linalg.norm(h); axis = h / length
            q = xyz - np.array(v[:3]); t = q @ axis
            return np.maximum.reduce([np.linalg.norm(q-t[:, None]*axis, axis=1)-v[6], -t, t-length])
        if k == 'gq':
            a,b,c,d,e,f,g,h,j,l = v
            return a*x*x+b*y*y+c*z*z+d*x*y+e*y*z+f*z*x+g*x+h*y+j*z+l
        raise GeometryError('不支持曲面 ' + k)


@dataclass
class Cell:
    id: int
    material: int
    density: str
    expression: str
    tree: tuple | None
    error: str = ''
    parameters: str = ''


class Model:
    def __init__(self, text, parsed=None):
        self.cells = {}; self.surfaces = {}; self.diagnostics = []
        from mcnp_syntax import scan_cards
        self.title,cards=scan_cards(text) if parsed is None else parsed
        for sec, line, card in cards:
            if hasattr(self,'_checkpoint'):self._checkpoint()
            if sec == 2:
                continue
            try:
                if sec == 0:
                    self.read_cell(card)
                else:
                    self.read_surface(card)
            except (ValueError, IndexError) as e:
                self.diagnostics.append(f'第 {line} 行: {e}')
                if sec==0:
                    token=card.split()[0]
                    if token.isdigit() and int(token)>0:
                        cid=int(token)
                        if cid not in self.cells:self.cells[cid]=Cell(cid,0,'',card,None,str(e))
                        else:self.cells[cid].error=str(e)
                        if hasattr(self,'meta') and cid not in self.meta:
                            self.meta[cid]=dict(u=0,fill=None,matrix=np.eye(4),cellmatrix=np.eye(4))
        if not self.cells:
            raise GeometryError('未读取到栅元。需要标准的标题、栅元、空行、曲面、空行、数据段。')
        if hasattr(self,'finish_cards'):self.finish_cards()
        checked={}
        def validate(cid,stack=()):
            if cid in stack:return '栅元补集存在循环引用'
            if cid in checked:return checked[cid]
            if cid not in self.cells:return f'缺少栅元 {cid}'
            cell=self.cells[cid];error=cell.error
            if not error:
                pending=[cell.tree]
                while pending:
                    node=pending.pop()
                    if node[0]=='surface' and abs(node[1]) not in self.surfaces:error=f'缺少或不支持曲面 {abs(node[1])}';break
                    if node[0]=='cellnot':
                        error=validate(node[1],stack+(cid,))
                        if error:break
                    elif node[0]=='not':pending.append(node[1])
                    elif node[0] in ('and','or'):pending.extend(node[1:])
            checked[cid]=error;return error
        for cell in self.cells.values():
            cell.error=validate(cell.id)
            if cell.error:self.diagnostics.append(f'栅元 {cell.id}: {cell.error}')

    def read_cell(self, card):
        t = card.split(); cid = int(t[0])
        if cid <= 0 or cid in self.cells:
            raise GeometryError(f'无效或重复栅元编号 {cid}')
        if t[1].lower() == 'like':
            self.cells[cid] = Cell(cid, 0, '', card, None, '暂不支持 LIKE/BUT')
            return
        mat = int(t[1]); offset = 2 if mat == 0 else 3
        density = '' if mat == 0 else t[2]
        if mat<0 or (mat and (not np.isfinite(number(density)) or number(density)==0)):raise GeometryError(f'栅元 {cid} 的材料或密度无效')
        rest = ' '.join(t[offset:])
        match = re.search(r'[a-zA-Z*]', rest)
        expr = rest[:match.start()].strip() if match else rest
        params = rest[match.start():] if match else ''
        error = ''
        if re.search(r'(?i)\b(u|fill|lat|trcl)\s*=|\b(u|fill|lat|trcl)\s+|\*trcl', params):
            error = '暂不支持 U/FILL/LAT/TRCL，拒绝显示以免位置错误'
        try:
            tree = Expression(expr).tree
        except GeometryError as e:
            tree = None; error = str(e)
        self.cells[cid] = Cell(cid, mat, density, expr, tree, error, params)

    def read_surface(self, card):
        t = card.split(); sid = int(t[0].lstrip('*+'))
        if sid <= 0 or sid in self.surfaces:
            raise GeometryError(f'无效或重复曲面编号 {sid}')
        kind = t[1].lower()
        if kind not in COUNTS:
            raise GeometryError(f'曲面 {sid}: 不支持类型或变换 {kind}')
        v = [number(s) for s in t[2:]]
        if len(v) != COUNTS[kind] or not np.all(np.isfinite(v)):
            raise GeometryError(f'曲面 {sid}: {kind} 参数数量或数值错误')
        if kind == 'rpp' and any(v[i] >= v[i+1] for i in (0,2,4)):
            raise GeometryError(f'曲面 {sid}: RPP 上下界错误')
        if kind == 'rcc' and (np.linalg.norm(v[3:6]) == 0 or v[6] <= 0):
            raise GeometryError(f'曲面 {sid}: RCC 长度/半径错误')
        if kind.startswith(('s', 'c')) and v[-1] <= 0:
            raise GeometryError(f'曲面 {sid}: 半径必须大于零')
        self.surfaces[sid] = Surface(kind, v)

    def evaluate(self, cid, points, stack=()):
        if cid in stack:
            raise GeometryError('栅元补集存在循环引用')
        if cid not in self.cells:
            raise GeometryError(f'缺少栅元 {cid}')
        cell = self.cells[cid]
        if cell.error:
            raise GeometryError(cell.error)
        def ev(node):
            op = node[0]
            if op == 'surface':
                sid = abs(node[1])
                if sid not in self.surfaces:
                    raise GeometryError(f'缺少或不支持曲面 {sid}')
                f = self.surfaces[sid].field(points)
                return f >= 0 if node[1] > 0 else f < 0
            if op == 'cellnot':
                return ~self.evaluate(node[1], points, stack+(cid,))
            if op == 'not':
                return ~ev(node[1])
            a, b = ev(node[1]), ev(node[2])
            return a & b if op == 'and' else a | b
        return ev(cell.tree)


def build_mesh(model, cid, bounds, resolution):
    import pyvista as pv
    n = int(resolution)
    lo = np.array(bounds[::2]); hi = np.array(bounds[1::2])
    if np.any(hi <= lo):
        raise GeometryError('显示范围上界必须大于下界')
    spacing = (hi-lo)/(n-1)
    grid = pv.ImageData(dimensions=(n,n,n), spacing=spacing, origin=lo)
    mask = model.evaluate(cid, grid.points)
    cube = mask.reshape((n,n,n), order='F')
    truncated = any(np.any(a) for a in (cube[0],cube[-1],cube[:,0],cube[:,-1],cube[:,:,0],cube[:,:,-1]))
    # Padding closes occupied regions at the chosen preview domain boundary.
    padded = np.pad(cube, 1).astype(np.float32)
    volume = pv.ImageData(dimensions=padded.shape, spacing=spacing, origin=lo-spacing)
    volume.point_data['inside'] = padded.ravel(order='F')
    mesh = volume.contour([0.5], scalars='inside').triangulate()
    return mesh, truncated
