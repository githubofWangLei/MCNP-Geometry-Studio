from PySide6 import QtWidgets as W
from geometry import number
import user_materials as store

class UserMaterialDialog(W.QDialog):
    def __init__(self,parent,entry=None):
        super().__init__(parent);self.setWindowTitle('保存自定义材料到材料库');self.resize(720,620);self.saved=None
        entry=entry or {};form=W.QFormLayout(self)
        self.name=W.QLineEdit(entry.get('name',''));form.addRow('材料名称',self.name)
        self.density=W.QLineEdit();self.units=W.QComboBox();self.units.addItems(['质量密度 g/cm³','原子密度 原子/(barn·cm)'])
        row=W.QHBoxLayout();row.addWidget(self.density);row.addWidget(self.units);form.addRow('密度（未知可留空）',row)
        profiles=entry.get('densities',[])
        if profiles:
            choices=W.QComboBox();choices.addItems([p['text'] for p in profiles]);form.addRow('已识别密度',choices)
            choices.currentIndexChanged.connect(lambda i:self.set_density(profiles[i]['raw']));self.set_density(profiles[0]['raw'])
        elif entry.get('density'):self.set_density(entry['density'])
        self.source=W.QPlainTextEdit();self.source.setPlainText(entry.get('source') or '\n'.join(entry.get('comments',[])+entry.get('cards',[])+entry.get('related',[])) or 'M1 1001 2 8016 1')
        form.addRow('MCNP 材料卡及注释',self.source)
        note=W.QLabel('组成可填写任意核素 ZAID 及截面后缀；正配比为原子份额，负配比为质量份额。\n保存后可在“内置材料库 → 自定义”中选用；同名材料会另存并加序号。保存不会修改当前输入或栅元。');note.setWordWrap(True);form.addRow(note)
        self.error=W.QLabel();self.error.setWordWrap(True);form.addRow(self.error)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Save|W.QDialogButtonBox.Cancel);buttons.button(W.QDialogButtonBox.Save).setText('保存到材料库');buttons.button(W.QDialogButtonBox.Cancel).setText('取消');buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);form.addRow(buttons)
    def set_density(self,raw):
        value=number(raw);self.density.setText(f'{abs(value):.15g}');self.units.setCurrentIndex(0 if value<0 else 1)
    def save(self):
        try:
            raw=self.density.text().strip()
            if raw:
                value=number(raw)
                if value<=0:raise ValueError('请填写正数密度，再选择单位')
                raw=f'{value*(-1 if self.units.currentIndex()==0 else 1):.15g}'
            self.saved=store.save(self.name.text(),self.source.toPlainText(),raw);self.accept()
        except Exception as e:self.error.setText(str(e))
