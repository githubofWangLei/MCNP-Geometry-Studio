"""Material edits change cell headers only; input files are never written here."""
import re
import math
from PySide6 import QtCore, QtWidgets as W
from geometry import number


def cell_token_map(source):
    from mcnp_syntax import scan_cards
    _,cards=scan_cards(source);lines=source.splitlines(keepends=True);offsets=[0]
    for line in lines:offsets.append(offsets[-1]+len(line))
    result={}
    for index,(section,start,card) in enumerate(cards):
        if section!=0:continue
        cid=int(card.split()[0]);end=cards[index+1][1]-1 if index+1<len(cards) else len(lines)
        if cid in result:raise ValueError(f'重复栅元卡 {cid}')
        result[cid]=[]
        for n in range(start-1,end):
            raw=lines[n]
            if re.match(r'^\s{0,4}[cC](?:\s|$)',raw) or raw.lstrip().startswith('$'):continue
            code=raw.split('$',1)[0].rstrip('\r\n')
            result[cid].extend((m.group(),offsets[n]+m.start(),offsets[n]+m.end()) for m in re.finditer(r'[^\s&]+',code))
    return result


def cell_tokens(source, source_id):
    result=cell_token_map(source).get(source_id,[])
    if len(result) < 3 or result[1][0].lower() == 'like':
        raise ValueError('未找到标准栅元卡，或该栅元使用尚不支持编辑的 LIKE/BUT。')
    return result


def replace_cell_material(source, source_id, material, density):
    return replace_cell_materials(source,[source_id],material,density)


def replace_cell_materials(source, source_ids, material, density, token_map=None):
    token_map=cell_token_map(source) if token_map is None else token_map
    edits=[]
    for source_id in set(source_ids):
        tokens=token_map.get(source_id,[])
        if len(tokens)<3:raise ValueError(f'未找到栅元 {source_id}')
        if tokens[1][0].lower()=='like':
            start=tokens[3][2];end=tokens[-1][2]
            # Keep character offsets while excluding comments/continuation marks,
            # even between a keyword and its numeric value.
            card_text=[' ']*(end-start)
            for token,left,right in tokens[4:]:card_text[left-start:right-start]=token
            masked=''.join(card_text)
            additions=[]
            for key,value in [('mat',str(material)),('rho',density if material else '')]:
                match=re.search(r'(?i)\b'+key+r'\s*=?\s*([+\-\d.eEdD]+)',masked)
                if match and value:
                    edits.append((start+match.start(1),start+match.end(1),value))
                elif match:
                    for part in re.finditer(r'\S+',match.group()):
                        offset=start+match.start()
                        edits.append((offset+part.start(),offset+part.end(),''))
                elif value:additions.append(key+'='+value)
            if additions:edits.append((end,end,' '+' '.join(additions)))
            continue
        old=int(tokens[1][0]);value=str(material)
        if not old and material:value+=' '+density
        edits.append((tokens[1][1],tokens[1][2],value))
        if old:edits.append((tokens[2][1],tokens[2][2],density if material else ''))
    parts=[];last=len(source)
    for start,end,value in sorted(edits,reverse=True):
        parts.extend([source[end:last],value]);last=start
    parts.append(source[:last])
    return ''.join(reversed(parts))


class CellPropertiesDialog(W.QDialog):
    def __init__(self, window, cid):
        super().__init__(window); self.window=window; self.cids=[cid] if isinstance(cid,int) else list(dict.fromkeys(cid));self.cid=self.cids[0]
        cells=[window.model.scene[key] for key in self.cids];cell=cells[0]
        sources={c.source for c in cells};materials={c.material for c in cells}
        self.setWindowTitle(f'栅元 {cell.source} · 属性' if len(sources)==1 else f'批量栅元属性 · {len(sources)} 个栅元')
        self.setMinimumWidth(480); layout=W.QFormLayout(self)
        count=sum(c.source in sources for c in window.model.scene.values())
        names=', '.join(map(str,sorted(sources)))
        label=W.QLabel(f'已选 {len(self.cids)} 个实例 / {len(sources)} 个源栅元\n源栅元：{names[:200]}'+('…' if len(names)>200 else '')+f'\n修改将同步这些栅元的 {count} 个装配实例，以及通过 LIKE 继承材料或密度的栅元。')
        label.setWordWrap(True); layout.addRow(label)
        self.material=W.QComboBox()
        entries=window.material_library_data
        if len(materials)>1:self.material.addItem('请选择统一材料（当前多种材料）',None)
        for mid in sorted(set([0]) | materials | {m for m,e in entries.items() if e['cards']}):
            self.material.addItem('M0 · 真空' if mid==0 else f'M{mid}',mid)
        self.material.setCurrentIndex(self.material.findData(cell.material) if len(materials)==1 else 0)
        layout.addRow('材料',self.material)
        self.density=W.QLineEdit(); self.density.setPlaceholderText('请输入大于 0 的密度')
        self.units=W.QComboBox(); self.units.addItems(['质量密度 · g/cm³','原子数密度 · 原子/(barn·cm)'])
        self.recognized=W.QComboBox();self.density_hint=W.QLabel();self.density_hint.setWordWrap(True)
        layout.addRow('已识别密度',self.recognized)
        layout.addRow('材料密度（可修改）',self.density);layout.addRow('密度单位',self.units);layout.addRow(self.density_hint)
        self.recognized.currentIndexChanged.connect(self.use_recognized_density)
        self.material.currentIndexChanged.connect(self.material_changed);self.material_changed()
        if len(materials)==1 and cell.material and len({c.density for c in cells})==1:
            self.set_density(cell.density)
            index=self.recognized.findData(f'{number(cell.density):.15g}')
            if index>=0:self.recognized.setCurrentIndex(index)
        note=W.QLabel('应用后立即更新显示和输入编辑区，不写入原文件。\n需要保留时，请使用“文件 → 另存输入”或保存 state。')
        note.setWordWrap(True);layout.addRow(note)
        self.error=W.QLabel();self.error.setStyleSheet('color:#c0392b');self.error.setWordWrap(True);layout.addRow(self.error)
        self.buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel)
        self.buttons.button(W.QDialogButtonBox.Ok).setText('应用')
        self.buttons.button(W.QDialogButtonBox.Cancel).setText('取消')
        self.buttons.accepted.connect(self.apply);self.buttons.rejected.connect(self.reject);layout.addRow(self.buttons)

    def toggle_density(self):
        enabled=self.material.currentData() not in (0,None);self.density.setEnabled(enabled);self.units.setEnabled(enabled);self.recognized.setEnabled(enabled and self.recognized.count()>0)

    def set_density(self,raw):
        value=number(raw);self.density.setText(f'{abs(value):.15g}');self.units.setCurrentIndex(0 if value<0 else 1)

    def use_recognized_density(self):
        raw=self.recognized.currentData()
        if raw is not None:self.set_density(raw)

    def material_changed(self):
        mid=self.material.currentData();profiles=self.window.material_library_data.get(mid,{}).get('densities',[])
        self.recognized.blockSignals(True);self.recognized.clear()
        for profile in profiles:self.recognized.addItem(f"{profile['text']} · {profile['cells']} 栅元",profile['raw'])
        self.recognized.blockSignals(False);self.density.clear()
        if profiles:self.use_recognized_density()
        self.density_hint.setText('真空无须填写密度。' if mid==0 else '请先选择统一材料。' if mid is None else
            '存在多种密度，默认填入使用最多的一种；可从上方选择或手动更正。' if len(profiles)>1 else
            '已从输入栅元卡自动填入密度，可手动更正。' if profiles else '该材料未识别到栅元密度，请填写；不根据核素配比猜测密度。')
        self.toggle_density()

    def apply(self):
        try:
            material=self.material.currentData();density=''
            if material is None:raise ValueError('请选择要统一设置的材料。')
            if material:
                value=number(self.density.text().strip())
                if not math.isfinite(value) or value<=0:raise ValueError('请输入大于 0 的材料密度，并确认单位。')
                density=f'{-value if self.units.currentIndex()==0 else value:.15g}'
            self.window.apply_cells_material(self.cids,material,density)
        except (ValueError,KeyError) as error:
            self.error.setText(str(error));return
        self.accept()


class CellPropertiesMixin:
    def __init__(self):
        super().__init__()
        self.table.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self._selection_timer=QtCore.QTimer(self);self._selection_timer.setSingleShot(True)
        self._selection_timer.timeout.connect(self.update_selection_highlights)
        self.table.itemSelectionChanged.connect(lambda:self._selection_timer.start(0))
        self.menus['编辑'].addAction('栅元属性…',self.edit_cell_properties)

    def update_selection_highlights(self):
        if self.busy():return
        self.remove_overlays();self.draw_overlays();self.update_info();self.view.render()

    def edit_cell_properties(self):
        ids=self.selected_cell_ids()
        if self.busy() or not ids:return
        CellPropertiesDialog(self,ids).exec()

    def selected_cell_ids(self):
        if self.model is None:return []
        return [item.data(0,QtCore.Qt.UserRole) for item in self.table.selectedItems()
                if item.data(0,QtCore.Qt.UserRole) in self.model.scene]

    def set_selected_visible(self,visible):
        if self.busy():return
        ids=self.selected_cell_ids()
        if not ids:return super().set_selected_visible(visible)
        blocked=self.table.blockSignals(True)
        try:
            for key in ids:self.cell_items[key].setCheckState(0,QtCore.Qt.Checked if visible else QtCore.Qt.Unchecked)
            self.sync_groups(list({self.model.scene[key].material:self.cell_items[key].parent() for key in ids}.values()))
        finally:self.table.blockSignals(blocked)
        self.refresh()
        missing=[key for key in ids if visible and key not in self.meshes and self.can_retry_cell(key)]
        if missing:self.restore_missing(self.capture_state(),missing)
        else:self.statusBar().showMessage(f'已'+('显示' if visible else '隐藏')+f' {len(ids)} 个选中栅元实例')

    def context_menu(self,position):
        if self.busy():return
        local=self.table.viewport().mapFromGlobal(position)
        if self.table.viewport().rect().contains(local):
            item=self.table.itemAt(local)
            if item is not None:
                if item.isSelected():self.table.setCurrentItem(item,0,QtCore.QItemSelectionModel.NoUpdate)
                else:self.table.clearSelection();self.table.setCurrentItem(item)
        menu=W.QMenu(self)
        action=menu.addAction('属性…',self.edit_cell_properties)
        action.setEnabled(bool(self.selected_cell_ids()))
        action=menu.addAction('定位栅元文本位置',self.locate_cell_text)
        action.setEnabled(self.model is not None and self.selected() in self.model.scene)
        menu.addSeparator()
        for name,slot in [('显示选中栅元',lambda:self.set_selected_visible(True)),('隐藏选中栅元',lambda:self.set_selected_visible(False)),('定位选中栅元',self.focus_selected),('修改材料颜色',self.change_color)]:menu.addAction(name,slot)
        menu.exec(position)

    def apply_cell_material(self,cid,material,density):
        return self.apply_cells_material([cid],material,density)

    def apply_cells_material(self,cids,material,density):
        if self.busy():raise ValueError('请等待当前操作完成。')
        cids=list(dict.fromkeys(cids))
        if not cids:raise ValueError('请先选中栅元。')
        sources={self.model.scene[key].source for key in cids};cid=cids[0]
        if material!=0 and not self.material_library_data.get(material,{}).get('cards'):
            raise ValueError('请选择输入材料库中已有定义的材料。')
        if material:
            value=number(density)
            if not math.isfinite(value) or value==0:raise ValueError('非真空材料需要有效的非零密度。')
        else:density=''
        edited=self.editor.toPlainText()
        built_tokens=cell_token_map(self.built_source);edited_tokens=cell_token_map(edited)
        for source in sources:
            if [t[0] for t in edited_tokens.get(source,[])] != [t[0] for t in built_tokens.get(source,[])]:
                raise ValueError(f'栅元 {source} 在输入编辑区已有未重建的修改，请先重建；此次批量修改未应用。')
        new_built=replace_cell_materials(self.built_source,sources,material,density,built_tokens)
        new_edited=replace_cell_materials(edited,sources,material,density,edited_tokens)
        if new_built==self.built_source:return
        # Use the loader's LIKE/BUT resolver, including independent MAT and RHO
        # overrides. Validate the entire inheritance change before committing it.
        from mcnp_syntax import scan_cards,resolve_like
        _,cards=scan_cards(new_built)
        resolved=resolve_like(cards)
        old_cards={card.split(None,1)[0]:card for section,_,card in self.model._parsed_cards if section==0}
        changes={}
        for section,_,card in resolved:
            if section!=0:continue
            header=card.split(None,3)
            if old_cards.get(header[0])==card:continue
            source_id,mid=int(header[0]),int(header[1])
            rho=header[2] if mid else ''
            if mid:
                value=number(rho)
                if not math.isfinite(value) or value==0:
                    raise ValueError(f'栅元 {source_id} 继承的材料密度无效。')
            changes[source_id]=(mid,rho)
        for source_id,values in changes.items():
            cell=self.model.cells[source_id]
            cell.material,cell.density=values
        affected=[]
        for key,cell in self.model.scene.items():
            if cell.source in changes:
                cell.material,cell.density=changes[cell.source]
                affected.append(key)
        self.model.source=new_built
        self.model._parsed_cards=resolved
        self.model.cards=[[],[],[]]
        for section,_,card in cards:self.model.cards[section].append(card)
        self.built_source=new_built;self.previous_source=new_built;self._requested_source=new_built
        self.editor.setPlainText(new_edited);self.dirty=True
        blocked=self.table.blockSignals(True);self.table.setUpdatesEnabled(False)
        selected=set(self.selected_cell_ids()) | set(cids)
        try:
            for key in affected:
                mid=self.model.scene[key].material
                if mid not in self.material_items:
                    group=W.QTreeWidgetItem([f'材料 M{mid}'+('（真空）' if mid==0 else ''),''])
                    group.setData(0,QtCore.Qt.UserRole+1,mid);group.setCheckState(0,QtCore.Qt.Unchecked)
                    self.material_items[mid]=group;self.table.addTopLevelItem(group)
                    self.set_material_color(mid,self.material_color(mid),render=False)
                target=self.material_items[mid]
                item=self.cell_items[key];parent=item.parent()
                if parent is not target:parent.takeChild(parent.indexOfChild(item));target.addChild(item)
                item.setData(0,QtCore.Qt.UserRole+1,mid)
            for mid,group in list(self.material_items.items()):
                if not group.childCount():
                    self.table.takeTopLevelItem(self.table.indexOfTopLevelItem(group));del self.material_items[mid];continue
                members={self.model.scene[group.child(i).data(0,QtCore.Qt.UserRole)].source for i in range(group.childCount())}
                group.setText(1,f'{len(members)} 栅元 / {group.childCount()} 实例')
            self.table.clearSelection()
            for key in selected:self.cell_items[key].setSelected(True)
            self.table.setCurrentItem(self.cell_items[cid],0,QtCore.QItemSelectionModel.NoUpdate);self.cell_items[cid].parent().setExpanded(True);self.sync_groups()
        finally:self.table.blockSignals(blocked);self.table.setUpdatesEnabled(True)
        section=getattr(self,'_section_result',None)
        if section:
            for record in section['records']:record['material']=self.model.scene[record['cid']].material
            canvas=self.section_canvas
            canvas.paths=[(key,self.model.scene[key].material,filled,opened,bounds) for key,_,filled,opened,bounds in canvas.paths]
            canvas.paths.sort(key=lambda item:item[1]!=0)
        self.populate_material_library();self.filter_rows(self.search.text());self.refresh();self.show_cell_info_page()
        self.statusBar().showMessage(f'{len(sources)} 个源栅元已改为 M{material}，同步 {len(affected)} 个实例 · 输入已修改，尚未保存到文件')
