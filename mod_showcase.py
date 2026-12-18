"""Animated, non-interactive example inside Lyra's Mods step. No I/O."""
from math import pi, cos
from time import monotonic
import sys
from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF
from PyQt6.QtGui import QPainter, QFont, QColor, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget
from src.i18n import current_language, translate_ui_phrase

COPY = {
'en': ('Example','Downloads','Open','Select folder','Update','Updated','Extract .rar first','Review update'),
'nl': ('Voorbeeld','Downloads','Openen','Map selecteren','Bijwerken','Bijgewerkt','Pak .rar eerst uit','Update bekijken'),
'de': ('Beispiel','Downloads','Öffnen','Ordner wählen','Aktualisieren','Aktualisiert','.rar zuerst entpacken','Update prüfen'),
'fr': ('Exemple','Téléchargements','Ouvrir','Choisir ce dossier','Mettre à jour','À jour','Extraire le .rar d’abord','Vérifier la mise à jour'),
'ru': ('Пример','Загрузки','Открыть','Выбрать папку','Обновить','Обновлено','Сначала распакуйте .rar','Проверить обновление'),
'zh_CN': ('示例','下载','打开','选择文件夹','更新','已更新','先解压 .rar','查看更新'),
'ja': ('例','ダウンロード','開く','フォルダーを選択','更新','更新済み','先に .rar を解凍','更新を確認'),
'ko': ('예시','다운로드','열기','폴더 선택','업데이트','업데이트됨','.rar 먼저 압축 해제','업데이트 확인'),
}

class Showcase(QWidget):
    """The preview plays only while visible. Reduced motion keeps all routes in view."""
    def __init__(self,w,parent):
        super().__init__(parent)
        self.setObjectName('modShowcase')
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedHeight(137)
        self.host=w
        self.clock=QTimer(self,interval=42)
        self.clock.timeout.connect(self.tick)
        self.reset()

    def reset(self):
        self.copy=COPY.get(current_language(),COPY['en'])
        self.buttons=[translate_ui_phrase(t) for t in ('Add ZIP','Add Folder')]
        self.setAccessibleName(self.copy[0]+' · '+self.buttons[0]+' ScanTools.zip · '+self.buttons[1]+' ScanTools · '+self.copy[6]+' · '+self.copy[4]+' 1.1.0')
        self.reduced=bool(self.host._pref_reduced)
        self.origin=monotonic()
        self.t=0.
        self.clock.stop()
        if self.isVisible() and not self.reduced:self.clock.start()
        self.update()

    def tick(self):
        self.t=(monotonic()-self.origin)%14.
        self.update()

    def showEvent(self,event):
        super().showEvent(event)
        self.reset()

    def hideEvent(self,event):
        self.clock.stop()
        super().hideEvent(event)

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.scene(p)
        finally:p.end()

    def scene(self,p):
        W=self.width()
        t=self.t
        c=self.copy
        accent=QColor(self.host.orbit_accent)
        dim='#9bafc3'
        paper='#eef4f9'
        line='#35404d'
        dark='#0c131d'
        def plate(x,y,w,h,fill,border=None,r=5):
            p.setPen(QPen(QColor(border),1) if border else Qt.PenStyle.NoPen)
            p.setBrush(QColor(fill))
            p.drawRoundedRect(QRectF(x,y,w,h),r,r)
        def label(x,y,w,text,color=paper,px=12,bold=False,center=False):
            f=QFont('Segoe UI')
            f.setPixelSize(px)
            f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
            p.setFont(f)
            p.setPen(QColor(color))
            align=Qt.AlignmentFlag.AlignCenter if center else Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft
            p.drawText(QRectF(x,y,w,20),align,p.fontMetrics().elidedText(text,Qt.TextElideMode.ElideRight,int(w)))
        def icon(x,y,folder):
            gold='#e6b35c'
            if folder:
                plate(x,y+1,8,6,gold,None,1)
                plate(x,y+4,17,11,'#ffd484',None,2)
            else:
                plate(x+1,y,13,16,'#d7e5f1',None,2)
                for k in range(5):plate(x+6+k%2*2,y+2*k,2,2,dark,None,0)
                plate(x+6,y+11,4,3,dark,None,1)
        def ease(a):return .5-.5*cos(max(0,min(a,1))*pi)
        def pointer(x,y,phase):
            if 0<=phase<.32:
                r=4+phase*40
                halo=QColor(accent)
                halo.setAlphaF(max(0.,1-phase/.32))
                p.setPen(QPen(halo,1.8))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x,y),r,r)
            p.setPen(QPen(QColor('#0b1118'),1.4))
            p.setBrush(QColor('white'))
            p.drawPolygon(QPolygonF([QPointF(x+i,y+j) for i,j in [(0,0),(1,17),(5,13),(9,20),(12,18),(8,11),(14,11)]]))
        plate(.5,.5,W-1,135,dark,line,8)
        phase=0 if t<5 else 1 if t<10 else 2
        if not self.reduced:
            for i in range(3):
                plate(W-79+i*23,14,18,3,accent if i==phase else line,None,1)
        label(12,5,W-100,c[0].upper()+'    /    MODS',accent,11,True)
        if self.reduced:
            for i,(name,example) in enumerate([(self.buttons[0],'ScanTools.zip'),(self.buttons[1],'ScanTools    ·    '+c[6]),(c[4],'1.0.0   →   1.1.0')]):
                y=32+i*32
                label(14,y,135,name,accent,12,True)
                label(146,y,W-158,example)
            return
        if phase==2:
            plate(11,33,W-22,89,'#18232e',line)
            label(23,43,W-48,c[7] if t<12.5 else '✓   '+c[5],accent,13,True)
            label(23,72,W-190,'Scan Tools',paper,14,True)
            label(23,93,W-190,'1.0.0   →   1.1.0' if t<12.5 else '1.1.0',dim)
            if t<12.5:
                plate(W-165,72,140,32,accent)
                label(W-165,78,140,c[4],dark,12,True,True)
                s=ease((t-10.4)/1.6)
                pointer(130+(W-215)*s,70+20*s, t-12.1)
            else:
                plate(W-159,86,127,4,line)
                plate(W-159,86,127*ease((t-12.5)/.5),4,accent)
            return
        a=t-5*phase
        if a<1.38:
            width=(W-36)/2
            for i,name in enumerate(self.buttons):
                x=12+i*(width+12)
                plate(x,52,width,37,'#1c2b37',accent if i==phase else line)
                label(x,60,width,name,accent if i==phase else paper,13,True,True)
            s=ease(a/.9)
            x=12+phase*(width+12)+width*.54
            pointer(W*.5+(x-W*.5)*s,105-34*s,a-1.04)
            return
        p.save()
        p.translate(0,8*(1-ease((a-1.38)/.3)))
        plate(11,30,W-22,96,'#1a2631',line)
        sub='C:\\  ›  '+c[1] if sys.platform=='win32' else '~/'+c[1]+'/'
        label(22,33,W-48,sub,dim)
        plate(20,56,W-40,26,'#293c4b' if a>=2.47 else '#111924',accent if a>=2.47 else None,3)
        icon(29,61,phase==1)
        label(56,59,W-96,'ScanTools.zip' if not phase else 'ScanTools',paper,13,True)
        if phase and a<4.64:label(23,92,W-190,c[6],dim)
        plate(W-161,89,140,27,accent)
        label(W-161,92,140,c[2+phase],dark,12,True,True)
        s=ease((a-1.5)/.86)
        u=ease((a-2.9)/1.08)
        if a<4.64:pointer(62+65*s+(W-209)*u,41+29*s+32*u,a-2.47 if a<3 else a-4.18)
        else:label(22,92,W-190,'✓   Scan Tools',accent,12,True)
        p.restore()
