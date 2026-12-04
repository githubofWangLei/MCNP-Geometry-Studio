from pathlib import Path
import json,os,tempfile
from PySide6 import QtWidgets as W
from builtin_materials import database,read_index,recipe_card

class BuiltinMaterialsDialog(W.QDialog):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.setWindowTitle('内置材料库 · 按需使用');self.resize(670,700)
        from diagnostics import ROOT
        self.store=ROOT/'cross_section_profiles.json'
        try:self.profiles=json.loads(self.store.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.profiles=[]
        self.profiles=[p for p in self.profiles if isinstance(p,dict) and all(isinstance(p.get(k),str) and p[k] for k in ('family','version','path'))] if isinstance(self.profiles,list) else []
        form=W.QFormLayout(self);self.templates=database()['materials'];self.template=W.QComboBox()
        self.template.addItems([r['name'] for r in self.templates]);form.addRow('内置配方',self.template)
        self.form=form
        custom=W.QHBoxLayout()
        for label,slot in [('新建自定义材料…',self.new_custom),('保存当前配方到材料库',self.save_recipe)]:
            button=W.QPushButton(label);button.clicked.connect(slot);custom.addWidget(button)
        form.addRow(custom)
        self.name=W.QLineEdit();form.addRow('使用时的材料名称',self.name)
        self.density=W.QDoubleSpinBox();self.density.setDecimals(8);self.density.setRange(.00000001,1000);form.addRow('质量密度 / g/cm³',self.density)
        self.elements=W.QPlainTextEdit();self.elements.setMaximumHeight(150);form.addRow('元素质量份额（可编辑）',self.elements)
        self.reference=W.QLabel();self.reference.setWordWrap(True);form.addRow(self.reference)
        self.profile=W.QComboBox();self.profile.addItem('未指定截面（几何用途）',None)
        for p in self.profiles:self.profile.addItem(p['family']+' '+p['version']+' | '+Path(p['path']).name,p)
        form.addRow('截面库与版本',self.profile)
        self.suffix=W.QComboBox();form.addRow('实际 ACE 表后缀',self.suffix)
        register=self.register_button=W.QPushButton('登记截面库 / 版本（xsdir 或 OpenMC XML）…');register.clicked.connect(self.register);form.addRow(register)
        self.coverage=W.QLabel();self.coverage.setWordWrap(True);form.addRow(self.coverage)
        self.note=W.QLabel('内置配方不会自动进入输入材料列表。使用时分配空闲 M 编号，并写入名称、密度与来源注释；原文件不自动保存。\n截面库名称和版本由您核对登记；不按库名猜测后缀、不下载大型截面数据。热散射 S(a,b) 需另行匹配。');self.note.setWordWrap(True);form.addRow(self.note)
        self.error=W.QLabel();self.error.setWordWrap(True);self.error.setStyleSheet('color:#b03030');form.addRow(self.error)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel);buttons.button(W.QDialogButtonBox.Ok).setText('使用并加入输入材料列表');buttons.button(W.QDialogButtonBox.Cancel).setText('取消');buttons.accepted.connect(self.apply);buttons.rejected.connect(self.reject);form.addRow(buttons)
        self.template.currentIndexChanged.connect(self.choose);self.profile.currentIndexChanged.connect(self.choose_profile);self.refresh_custom();self.choose(0);self.choose_profile()
    def refresh_custom(self):
        import user_materials
        base=len(database()['materials']);index=self.template.currentIndex();self.template.blockSignals(True)
        while self.template.count()>base:self.template.removeItem(self.template.count()-1)
        self.templates=database()['materials']
        try:
            for r in user_materials.load():
                self.templates.append(dict(name=r['name'],user_record=r));self.template.addItem('自定义 · '+r['name'])
        except Exception as e:self.error.setText(str(e))
        self.template.setCurrentIndex(min(max(index,0),self.template.count()-1));self.template.blockSignals(False)
    def new_custom(self):
        from user_materials_ui import UserMaterialDialog
        dialog=UserMaterialDialog(self)
        if dialog.exec()==W.QDialog.Accepted:
            self.refresh_custom();self.template.setCurrentIndex(self.template.count()-1)
    def save_recipe(self):
        try:
            from user_materials_ui import UserMaterialDialog
            r=self.templates[self.template.currentIndex()]
            if 'user_record' in r:entry=r['user_record']
            else:entry=dict(name=self.name.text(),density=f'{-self.density.value():.15g}',source=self.recipe_text(1))
            dialog=UserMaterialDialog(self,entry)
            if dialog.exec()==W.QDialog.Accepted:self.refresh_custom();self.template.setCurrentIndex(self.template.count()-1)
        except Exception as e:self.error.setText(str(e))
    def recipe_text(self,mid):
        elements={}
        for line in self.elements.toPlainText().splitlines():
            if not line.strip():continue
            s,v=line.split();elements[s]=elements.get(s,0)+float(v)
        return recipe_card(self.name.text(),self.density.value(),elements,mid,self.profile.currentData(),self.suffix.currentText(),self.templates[self.template.currentIndex()]['reference'])
    def choose(self,i):
        if i<0:return
        r=self.templates[i];self.name.setText(r['name']);user=r.get('user_record')
        self.density.setEnabled(not user);self.profile.setEnabled(not user);self.suffix.setEnabled(not user);self.elements.setReadOnly(bool(user))
        for field in [self.profile,self.suffix]:field.setVisible(not user);self.form.labelForField(field).setVisible(not user)
        self.register_button.setVisible(not user)
        self.form.labelForField(self.elements).setText('材料卡（保存原文）' if user else '元素质量份额（可编辑）')
        if user:
            from material_library import density_label
            self.elements.setPlainText(user['source']);self.reference.setText('密度：'+(density_label(user['density']) if user['density'] else '未指定')+' · 来源：'+user.get('origin','自定义'))
            self.density.hide();self.form.labelForField(self.density).hide();self.coverage.setText('按保存的材料卡原样使用核素、配比和截面后缀；修改请点击“保存当前配方到材料库”，另存新材料。');return
        self.density.show();self.form.labelForField(self.density).show();self.density.setValue(r['density'])
        self.elements.setPlainText('\n'.join(f'{s} {v:.12g}' for s,v in r['elements'].items()));self.reference.setText('配方来源：'+r['reference'])
        self.choose_profile()
    def choose_profile(self,*_):
        self.suffix.clear();p=self.profile.currentData()
        if p is None:self.coverage.setText('无 ACE 后缀；可用于几何和材料编辑，未声明输运截面可用。');return
        try:
            index=read_index(p['path']);self.suffix.addItems(sorted({k.split('.')[1] for k in index['tables']}))
            self.coverage.setText(f"{index['kind']}；{len(index.get('nuclides',index['tables']))} 个条目。"+('OpenMC 格式仅核素覆盖参考，不能替代 MCNP ACE。' if index['kind']!='MCNP ACE' else '使用前逐核素检查目录表和文件存在性；并非输运运行验收。'))
        except Exception as e:self.coverage.setText(str(e))
    def register(self):
        path,_=W.QFileDialog.getOpenFileName(self,'选择截面索引','','索引 (xsdir* *.xml);;全部文件 (*)')
        if not path:return
        try:index=read_index(path)
        except Exception as e:self.error.setText(str(e));return
        family,ok=W.QInputDialog.getItem(self,'库名称','选择评价库（ENDL 与 ENDF/B 是不同库）',['FENDL','CENDL','ENDL','ENDF/B','JEFF','JENDL','TENDL','自定义'],0,True)
        if not ok:return
        versions={'FENDL':['3.2c','3.2','3.1d','3.1','2.1'],'CENDL':['3.2','3.1'],'ENDL':['2011.0','2009'],'ENDF/B':['VIII.1','VIII.0','VII.1']}
        version,ok=W.QInputDialog.getItem(self,'版本','填写索引实际对应的版本（由您核对，不由后缀推断）',versions.get(family,['请填写']),0,True)
        if not ok or not version.strip():return
        p=dict(family=family,version=version,path=path,kind=index['kind']);self.profiles.append(p)
        self.store.parent.mkdir(parents=True,exist_ok=True);temp=self.store.with_suffix('.tmp');temp.write_text(json.dumps(self.profiles,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(self.store)
        self.profile.addItem(family+' '+version+' | '+Path(path).name,p);self.profile.setCurrentIndex(self.profile.count()-1)
    def apply(self):
        if self.window.busy() or self.window.model is None:self.error.setText('请先加载输入并等待任务完成');return
        try:
            r=self.templates[self.template.currentIndex()]
            if 'user_record' in r:
                import user_materials
                user_materials.use(self.window,r['user_record'],self.name.text());self.accept();return
            from material_catalog import inventory
            used=set(inventory(self.window.editor.toPlainText()))|set(inventory(self.window.built_source))|set(self.window._catalog_profiles);mid=1
            while mid in used:mid+=1
            text=self.recipe_text(mid)
            fd,path=tempfile.mkstemp(suffix='.i');os.close(fd)
            try:
                Path(path).write_text(text,encoding='utf-8');planned=self.window.import_material_path(path,origin='内置材料库 / '+self.templates[self.template.currentIndex()]['name'])
            finally:Path(path).unlink(missing_ok=True)
            actual=planned[0]['new'];profile=self.window._catalog_profiles[actual];profile['name']=self.name.text().strip();profile['origin']='内置材料库 / '+self.templates[self.template.currentIndex()]['name']
            self.window.populate_material_library();self.window.show_material_info(self.window.material_library_rows[actual]);self.accept()
        except Exception as e:self.error.setText(str(e))
