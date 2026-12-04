"""Resizable credits UI; append future contributors to ACKNOWLEDGEMENTS."""
from pathlib import Path
from PySide6 import QtCore,QtGui,QtWidgets as W

VERSION='0.56'
DEVELOPER='MCNP Geometry Studio团队王磊和他的codex'
ACKNOWLEDGEMENTS=['刘军涛','牛璐莹','张睿智']


DONATION_IMAGES = (
    ('支付宝', 'donation_alipay.jpg'),
    ('微信支付', 'donation_wechat.jpg'),
)


def donation_available():
    assets = Path(__file__).resolve().parent / 'assets'
    return all((assets / filename).is_file() for _, filename in DONATION_IMAGES)


class CreditsDialog(W.QDialog):
    def __init__(self,parent=None,tab=0):
        super().__init__(parent);self.setWindowTitle('关于 MCNP Geometry Studio');self.resize(660,480);self.setMinimumSize(540,400)
        layout=W.QVBoxLayout(self);self.tabs=W.QTabWidget();layout.addWidget(self.tabs)
        info=W.QWidget();form=W.QVBoxLayout(info)
        title=W.QLabel(f'MCNP Geometry Studio {VERSION}');title.setStyleSheet('font-size:22px;font-weight:600');form.addWidget(title)
        developer=W.QLabel('开发者：\n'+DEVELOPER);developer.setWordWrap(True);form.addWidget(developer)
        description=W.QLabel('本地 Qt / VTK 几何工作台\n坐标单位为 cm，栅元体积单位为 cm³。支持材料库、批量栅元操作、三维剖切、二维切面、图片导出和 state 保存恢复。');description.setWordWrap(True);form.addWidget(description);form.addStretch()
        self.tabs.addTab(info,'软件信息')
        thanks=W.QWidget();body=W.QVBoxLayout(thanks)
        heading=W.QLabel('致谢');heading.setStyleSheet('font-size:22px;font-weight:600');body.addWidget(heading)
        text=W.QLabel('感谢');text.setWordWrap(True);body.addWidget(text)
        self.contributors=W.QListWidget();self.contributors.setWordWrap(True)
        self.contributors.setFrameShape(W.QFrame.NoFrame)
        for name in ACKNOWLEDGEMENTS:self.contributors.addItem(name)
        self.contributors.setFixedHeight(min(240,max(40,len(ACKNOWLEDGEMENTS)*(self.contributors.fontMetrics().lineSpacing()+8)+8)))
        body.addWidget(self.contributors)
        note=W.QLabel('对软件开发提出的建议。');note.setWordWrap(True);body.addWidget(note)
        body.addStretch(1)
        self.tabs.addTab(thanks,'致谢')
        contact=W.QWidget();body=W.QVBoxLayout(contact)
        title=W.QLabel('联系作者');title.setStyleSheet('font-size:22px;font-weight:600');body.addWidget(title)
        email=W.QLabel('<a href="mailto:1689480109@qq.com">1689480109@qq.com</a>');email.setOpenExternalLinks(True);email.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction);body.addWidget(email)
        copy=W.QPushButton('复制邮箱');copy.clicked.connect(lambda:W.QApplication.clipboard().setText('1689480109@qq.com'));body.addWidget(copy)
        text=W.QLabel('遇到异常时，请说明操作步骤、输入文件的特点，并附上诊断日志。日志在本机自动记录；发送前可自行检查内容。');text.setWordWrap(True);body.addWidget(text)
        export=W.QPushButton('导出诊断日志…');export.clicked.connect(parent.export_diagnostic_log if parent is not None and hasattr(parent,'export_diagnostic_log') else lambda:None);body.addWidget(export)
        body.addStretch();self.tabs.addTab(contact,'联系作者')
        if donation_available():
            donation=W.QWidget();body=W.QVBoxLayout(donation)
            message=W.QLabel('感谢捐赠，感谢您对开发者的支持！\n您的支持将帮助 MCNP Geometry Studio 持续完善功能、修复问题和改进使用体验。每一份支持，我们都十分珍惜。')
            message.setWordWrap(True);body.addWidget(message)
            scroll=W.QScrollArea();scroll.setWidgetResizable(True)
            images=W.QWidget();columns=W.QHBoxLayout(images)
            self.donation_images=[]
            for name,filename in DONATION_IMAGES:
                column=W.QVBoxLayout()
                label=W.QLabel(name);label.setAlignment(QtCore.Qt.AlignCenter);column.addWidget(label)
                pixmap=QtGui.QPixmap(str(Path(__file__).resolve().parent/'assets'/filename))
                picture=W.QLabel();picture.setAlignment(QtCore.Qt.AlignCenter)
                picture.setPixmap(pixmap.scaled(250,400,QtCore.Qt.KeepAspectRatio,QtCore.Qt.SmoothTransformation))
                self.donation_images.append(picture);column.addWidget(picture)
                enlarge=W.QPushButton('查看大图');enlarge.clicked.connect(lambda checked=False,p=pixmap,n=name:self.show_donation_image(p,n))
                column.addWidget(enlarge);column.addStretch();columns.addLayout(column)
            scroll.setWidget(images);body.addWidget(scroll)
            self.tabs.addTab(donation,'捐赠支持')
        self.tabs.setCurrentIndex(tab if tab < self.tabs.count() else 0)
        if self.tabs.currentIndex()==3:self.resize(660,650)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Close);buttons.button(W.QDialogButtonBox.Close).setText('关闭');buttons.rejected.connect(self.reject);layout.addWidget(buttons)

    def show_donation_image(self,pixmap,name):
        dialog=W.QDialog(self);dialog.setWindowTitle(name+' · 捐赠支持')
        available=self.screen().availableGeometry().size()
        size=available*0.85
        dialog.resize(min(pixmap.width()+40,size.width()),min(pixmap.height()+80,size.height()))
        layout=W.QVBoxLayout(dialog);scroll=W.QScrollArea();scroll.setWidgetResizable(True)
        picture=W.QLabel();picture.setAlignment(QtCore.Qt.AlignCenter)
        picture.setPixmap(pixmap.scaled(dialog.width()-40,dialog.height()-80,QtCore.Qt.KeepAspectRatio,QtCore.Qt.SmoothTransformation))
        scroll.setWidget(picture);layout.addWidget(scroll)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Close);buttons.button(W.QDialogButtonBox.Close).setText('关闭')
        buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec()

