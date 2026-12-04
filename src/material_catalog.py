"""Material-only import; never evaluates foreign geometry or writes source files."""
import re,math,copy,textwrap
from pathlib import Path
from types import SimpleNamespace
from PySide6 import QtCore,QtWidgets as W
from advanced import logical_cards
from geometry import number
from cell_properties import cell_token_map
from material_library import read_materials,density_label


def inventory(source):
    from material_cards import material_density_cells
    cells=material_density_cells(source)
    return read_materials(source,SimpleNamespace(cells=cells,scene={}))


def plan_import(source,reserved):
    from material_cards import material_records,validate_material
    extracted=material_records(source)
    for record in extracted:
        if record['kind']=='m' and record['id']>0:validate_material(record)
    data=[r['card'] for r in extracted if r['id']>0];records=[];related={}
    for card in data:
        match=re.match(r'^m(\d+)\b',card,re.I)
        aux=re.match(r'^(?:mt|mx)(\d+)(?::\S+)?\s',card,re.I)
        if match:records.append((int(match[1]),card))
        elif aux:related.setdefault(int(aux[1]),[]).append(card)
    if not records:raise ValueError('未识别到 M 材料卡；可选择完整输入或仅含 M/MT/MX 的材料文本。')
    profiles=inventory(source)
    occupied=set(reserved)|{0}|{mid for mid,_ in records};allocated=set(reserved)|{0};candidate=1;result=[]
    for occurrence,(old,card) in enumerate(records,1):
        new=old
        if old in allocated:
            while candidate in occupied or candidate in allocated:candidate+=1
            new=candidate;candidate+=1
        allocated.add(new)
        renamed=re.sub(r'^m\d+',f'M{new}',card,count=1,flags=re.I)
        aux=[re.sub(r'^((?:mt|mx))\d+',lambda m:m[1]+str(new),c,count=1,flags=re.I) for c in related.get(old,[])]
        result.append(dict(old=old,new=new,card=renamed,related=aux,
                           densities=copy.deepcopy(profiles.get(old,{}).get('densities',[])),comments=copy.deepcopy(profiles.get(old,{}).get('comments',[])),name=profiles.get(old,{}).get('name',''),occurrence=occurrence))
    return result


def insert_material_cards(source,cards):
    from mcnp_syntax import scan_cards
    _,scanned=scan_cards(source)
    data_lines=[line for section,line,card in scanned if section==2]
    newline_match=re.search(r'\r\n|\n|\r',source)
    newline=newline_match.group() if newline_match else '\n'
    formatted='\n'.join(textwrap.fill(card,width=78,subsequent_indent='c ' if re.match(r'^c(?:\s|$)',card,re.I) else '     ',break_long_words=False,break_on_hyphens=False) for card in cards)+'\n'
    formatted=formatted.replace('\n',newline)
    lines=source.splitlines(keepends=True)
    if data_lines:
        start=min(data_lines)-1
        # Insert before the first data card's leading comments, so its density
        # and name cannot become attached to the newly imported material.
        while start>0 and (not lines[start-1].strip() or re.match(r'^\s{0,4}[cC](?:\s|$)',lines[start-1]) or lines[start-1].lstrip().startswith('$')):start-=1
        separator=next((i for i in range(start,min(data_lines)-1) if not lines[i].strip()),None)
        if separator is not None:start=separator+1
        offset=sum(len(line) for line in lines[:start])
        return source[:offset]+formatted+source[offset:]
    surfaces=[line for section,line,_ in scanned if section==1]
    if not surfaces or not any(section==0 for section,_,_ in scanned):
        raise ValueError('当前输入缺少栅元或曲面分段，请先修正输入。')
    for i in range(surfaces[-1],len(lines)):
        if not lines[i].strip():
            prefix=''.join(lines[:i+1])
            if not prefix.endswith(('\r','\n')):prefix+=newline
            return prefix+formatted+''.join(lines[i+1:])
    # EOF is a valid end to a geometry-only input. Start its first data card.
    end_line='' if source.endswith(('\r','\n')) else newline
    return source+end_line+newline+formatted


class MaterialCatalogMixin:
    def __init__(self):
        self._catalog_hidden=set();self._catalog_profiles={};self._catalog_history=[]
        super().__init__()
        bar=W.QHBoxLayout();self.import_material_button=W.QPushButton('加载材料');self.clear_material_button=W.QPushButton('清空材料')
        self.import_material_button.clicked.connect(self.import_material_dialog);self.clear_material_button.clicked.connect(self.clear_material_catalog)
        bar.addWidget(self.import_material_button);bar.addWidget(self.clear_material_button)
        self.material_library_box.layout().addSpacing(8)
        self.material_library_box.layout().addLayout(bar)
        self.material_library_box.layout().setContentsMargins(10,14,10,12)
        self.material_library.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.material_library.customContextMenuRequested.connect(self.material_catalog_menu)

    def loaded(self,result):
        if getattr(self,'_catalog_path',None)!=self.path or not self._catalog_profiles:
            self._catalog_hidden=set();self._catalog_profiles={};self._catalog_history=[]
        self._catalog_path=self.path
        super().loaded(result)

    def library_entries(self,entries):
        for mid,metadata in self._catalog_profiles.items():
            if mid not in entries:continue
            entry=entries[mid]
            # Current cell cards take precedence, then the imported cell/comment
            # profiles, then any extra comments now present in the edited text.
            current=entry['densities'];merged=[];raws=set()
            for p in [p for p in current if p['cells']>0]+metadata['densities']+current:
                if p['raw'] not in raws:merged.append(copy.deepcopy(p));raws.add(p['raw'])
            entry['densities']=merged
            entry['origin']=metadata['origin']
            entry['comments']=metadata.get('comments',entry.get('comments',[]))
            entry['name']=metadata.get('name') or entry.get('name','')
        return {mid:entry for mid,entry in entries.items() if mid not in self._catalog_hidden}

    def import_material_dialog(self):
        if self.busy() or self.model is None:return
        path,_=W.QFileDialog.getOpenFileName(self,'加载 MCNP 材料',str(self.path.parent if self.path else Path.home()),'MCNP 输入 (*.i *.inp *.mcnp *.txt);;全部文件 (*)')
        if not path:return
        try:self.import_material_path(path)
        except Exception as error:
            from diagnostics import failure
            failure('加载材料失败');W.QMessageBox.warning(self,'加载材料失败',str(error))

    def import_material_path(self,path,origin=None):
        if self.busy() or self.model is None:raise ValueError('请先加载几何并等待当前操作完成。')
        raw=Path(path).read_bytes()
        from material_cards import decode_material_file
        source=decode_material_file(raw)
        edited=self.editor.toPlainText()
        reserved=set(inventory(self.built_source))|set(inventory(edited))|set(self._catalog_profiles)
        planned=plan_import(source,reserved)
        cards=[c for record in planned for c in record['comments']+[record['card']]+record['related']]
        built=insert_material_cards(self.built_source,cards);pending=insert_material_cards(edited,cards)
        # Both text versions are prepared before applying any changes.
        self.built_source=built;self.previous_source=built;self._requested_source=built
        self.editor.setPlainText(pending);self.dirty=True
        origin=origin or str(Path(path))
        messages=[f'加载材料：{origin}', '重编号规则：保留未冲突编号；重复编号改为最小空闲正整数，避开当前输入、待编辑输入、此前导入及本次文件的原材料编号；MT/MX 关联卡编号同步修改。']
        for record in planned:
            mid=record['new'];self._catalog_hidden.discard(mid)
            self._catalog_profiles[mid]=dict(origin=origin,old=record['old'],densities=record['densities'],comments=record['comments'],name=record['name'])
            messages.append(f"第 {record['occurrence']} 张材料卡：M{record['old']} → M{mid}"+('（重号，已重新编号）' if mid!=record['old'] else '（保留编号）'))
        messages.append(f'已新增 {len(planned)} 个材料；定义已同步到输入编辑区，未保存原文件。当前栅元材料分配不变。')
        self._catalog_history+=messages
        for message in messages:self.message(message)
        self.populate_material_library();self.details_tabs.setCurrentWidget(self.log)
        self.statusBar().showMessage(f'已加载 {len(planned)} 个材料，重编号映射见解析与重建报告 · 输入未保存')
        return planned

    def clear_material_catalog(self):
        if self.busy():return
        self._catalog_hidden.update(self.material_library_data)
        self.populate_material_library()
        message='已清空材料库列表；当前几何、栅元材料分配及输入中的材料定义保持不变。'
        self._catalog_history.append(message);self.message(message);self.statusBar().showMessage(message)

    def delete_catalog_material(self,mid):
        if self.busy():return
        self._catalog_hidden.add(mid);self.populate_material_library()
        message=f'已从材料库移除 M{mid}；当前栅元及输入定义保持不变。'
        self._catalog_history.append(message);self.message(message);self.statusBar().showMessage(message)

    def material_catalog_menu(self,position):
        if self.busy():return
        item=self.material_library.itemAt(position)
        if item is None:return
        while item.parent() is not None:item=item.parent()
        mid=item.data(0,QtCore.Qt.UserRole);menu=W.QMenu(self)
        menu.addAction(f'删除材料 M{mid}',lambda:self.delete_catalog_material(mid))
        action=menu.addAction('保存到材料库…',lambda:self.save_catalog_material(mid));action.setEnabled(mid!=0 and len(self.material_library_data[mid]['cards'])==1)
        menu.exec(self.material_library.viewport().mapToGlobal(position))

    def save_catalog_material(self,mid):
        from user_materials_ui import UserMaterialDialog
        dialog=UserMaterialDialog(self,self.material_library_data[mid])
        if dialog.exec()==W.QDialog.Accepted:self.statusBar().showMessage('已保存到自定义材料库：'+dialog.saved['name'])

    def capture_state(self):
        state=super().capture_state()
        state['material_catalog']=dict(hidden=list(self._catalog_hidden),profiles=copy.deepcopy(self._catalog_profiles),history=list(self._catalog_history))
        return state

    def apply_state_settings(self,state):
        saved=state.get('material_catalog',{})
        hidden=saved.get('hidden',[]);profiles=saved.get('profiles',{});history=saved.get('history',[])
        checked={}
        for key,metadata in profiles.items():
            mid=int(key);density=[]
            for profile in metadata.get('densities',[]):
                value=number(profile['raw'])
                if not math.isfinite(value) or not value:raise ValueError('state 材料密度无效')
                density.append(dict(raw=profile['raw'],cells=int(profile['cells']),text=density_label(profile['raw']),**{k:str(profile[k]) for k in ('origin','evidence') if k in profile}))
            checked[mid]=dict(origin=str(metadata.get('origin','')),old=int(metadata.get('old',mid)),densities=density,comments=list(metadata.get('comments',[])),name=str(metadata.get('name','')))
        self._catalog_hidden={int(mid) for mid in hidden};self._catalog_profiles=checked;self._catalog_history=list(history)
        super().apply_state_settings(state)
        self.populate_material_library()
        for message in history:
            if message not in self.log.toPlainText():self.message(message)
