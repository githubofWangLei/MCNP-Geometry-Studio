"""Input material inventory; preserves MCNP fractions and unparsed options verbatim."""
import re
import math
from collections import Counter, defaultdict
from PySide6 import QtCore, QtGui, QtWidgets as W
from advanced import logical_cards
from geometry import number


def read_materials(source, model):
    materials = {}
    related = defaultdict(list)
    from material_cards import material_records
    for record in material_records(source):
        card=record['card']
        tokens = card.split()
        match = re.fullmatch(r'm(\d+)', tokens[0], re.I)
        auxiliary = re.fullmatch(r'(mt|mx)(\d+)(?::\S+)?', tokens[0], re.I)
        if auxiliary:
            related[int(auxiliary[2])].append(card)
        if not match:
            continue
        mid = int(match[1])
        entry = materials.setdefault(mid, {'cards': [], 'components': [], 'options': []})
        entry.setdefault('comments',[]).extend(record.get('comments',[]))
        names=[re.search(r'(?:Material name\s*[:：]|\bM'+str(mid)+r'\s+)\s*(.+)',line,re.I) for line in record.get('comments',[])]
        entry['name']=next((m[1].strip() for m in reversed(names) if m),'')
        entry['cards'].append(card)
        i = 1
        while i < len(tokens):
            if re.fullmatch(r'\d+(?:\.[\w]+)?', tokens[i]) and i + 1 < len(tokens):
                try:
                    value = number(tokens[i+1])
                    basis = '质量份额（原值）' if value < 0 else '原子份额（原值）'
                    entry['components'].append((tokens[i], tokens[i+1], basis))
                    i += 2
                    continue
                except ValueError:
                    pass
            entry['options'].append(tokens[i]); i += 1
    used = Counter(c.material for c in model.cells.values())
    instances = Counter(c.material for c in model.scene.values())
    densities = defaultdict(Counter)
    for cell in model.cells.values():
        if not cell.material:continue
        try:value=number(cell.density)
        except (ValueError,TypeError):continue
        if math.isfinite(value) and value!=0:densities[cell.material][f'{value:.15g}']+=1
    for mid in sorted(set(materials) | set(used)):
        entry = materials.setdefault(mid, {'cards': [], 'components': [], 'options': []})
        entry.update(cells=used[mid], instances=instances[mid], related=related[mid])
        entry['densities'] = [dict(raw=raw,cells=count,text=density_label(raw))
                              for raw,count in densities[mid].most_common()]
        from material_cards import comment_densities
        existing={p['raw'] for p in entry['densities']}
        entry['comment_densities']=comment_densities(entry.get('comments',[]))
        entry['densities'] += [p for p in entry['comment_densities'] if p['raw'] not in existing]
    return dict(sorted(materials.items()))


def density_label(raw):
    value=number(raw)
    return f'{abs(value):.15g} g/cm³' if value<0 else f'{value:.15g} 原子/(barn·cm)'


class MaterialLibraryMixin:
    def __init__(self):
        super().__init__()
        self.material_library_rows = {}
        self.material_library_data = {}
        box = self.material_library_box = W.QGroupBox('输入材料库')
        layout = W.QVBoxLayout(box)
        self.material_library_summary = W.QLabel('加载输入后自动识别材料卡')
        layout.addWidget(self.material_library_summary)
        self.material_library = W.QTreeWidget()
        self.material_library.setHeaderLabels(['材料编号', '材料名称 / 说明', '材料密度', '栅元数'])
        self.material_library.setMinimumHeight(150)
        self.material_library.setMaximumHeight(260)
        self.material_library.setColumnWidth(0,85);self.material_library.setColumnWidth(1,150);self.material_library.setColumnWidth(2,155)
        self.material_library.setToolTip('单击查看材料信息和注释；双击材料行修改颜色。')
        self.material_library.itemDoubleClicked.connect(self.edit_library_color)
        layout.addWidget(self.material_library)
        self.table.parentWidget().layout().insertWidget(
            self.table.parentWidget().layout().indexOf(self.table) + 2, box)

    def loaded(self, result):
        super().loaded(result)
        self.populate_material_library()

    def populate_material_library(self):
        self.material_library.clear(); self.material_library_rows = {}
        self.material_library_data = read_materials(self.built_source, self.model)
        if hasattr(self,'library_entries'):self.material_library_data=self.library_entries(self.material_library_data)
        defined = sum(bool(e['cards']) for e in self.material_library_data.values())
        self.material_library_summary.setText(f'{defined} 个材料定义 · 双击材料行修改颜色')
        for mid, entry in self.material_library_data.items():
            status = '真空' if mid == 0 else '未定义材料卡' if not entry['cards'] else f"{len(entry['components'])} 项组成"
            item = W.QTreeWidgetItem([f'M{mid}',entry.get('name') or status, '',str(entry['cells'])])
            profiles=entry['densities']
            item.setText(2,'0 g/cm³' if mid==0 else profiles[0]['text'] if len(profiles)==1 else f'多种密度（{len(profiles)}）' if profiles else '未识别（无密度记录）')
            item.setToolTip(2,'优先读取栅元卡，同时保留有明确单位的注释密度；不由组成猜测。\n'+'\n'.join(f"{p['text']} · {p.get('origin','栅元卡')} · {p['cells']} 栅元" for p in profiles))
            item.setData(0, QtCore.Qt.UserRole, mid)
            self.material_library.addTopLevelItem(item); self.material_library_rows[mid] = item
            details = '\n'.join(entry['cards'] + entry['related'])
            if entry.get('origin'):details='导入来源：'+entry['origin']+'\n'+details
            item.setToolTip(0, f"{entry['instances']} 个装配实例\n密度按栅元定义；配比未归一化。\n" + details)
            item.setToolTip(3, item.toolTip(0))
            self.update_library_color(mid)
        self.material_library.setRootIsDecorated(False)

    def update_library_color(self, mid):
        item = getattr(self, 'material_library_rows', {}).get(mid)
        if item:
            pix = QtGui.QPixmap(16, 16); pix.fill(QtGui.QColor(self.material_color(mid)))
            item.setIcon(0, QtGui.QIcon(pix))

    def set_material_color(self, mat, color, render=True):
        super().set_material_color(mat, color, render)
        self.update_library_color(int(mat))

    def refresh(self, *args, **kwargs):
        super().refresh(*args, **kwargs)
        for mid in getattr(self, 'material_library_rows', {}):
            self.update_library_color(mid)

    def edit_library_color(self, item, column):
        if item.parent() is not None:
            return
        mid = item.data(0, QtCore.Qt.UserRole)
        color = W.QColorDialog.getColor(QtGui.QColor(self.material_color(mid)), self, f'修改材料 M{mid} 的颜色')
        if color.isValid():
            self.set_material_color(mid, color.name())
