"""Navigation-only destinations for the existing command dialog."""
import re
import unicodedata
from PyQt6.QtCore import QTimer,Qt
from PyQt6.QtWidgets import QListWidgetItem
from orbit_i18n import tr

def norm(value):
    return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',str(value)).casefold()))

def matches(query,text):
    parts=norm(query).split()
    content=norm(text)
    joined=content.replace(' ','')
    return all(q in content or q in joined for q in parts)

def populate(items,query,actions,entries):
    if not items.property('finderStyled'):
        from wardrobe import color_set
        host=items.window().parentWidget()
        if hasattr(host,'empire'):
            c=color_set(host.empire)
            items.setStyleSheet("""
            QListWidget { background:%(deep)s; border:1px solid %(border)s; border-radius:5px; padding:4px; outline:0; color:#e7edf0; }
            QListWidget::item { padding:8px 10px; border-left:3px solid transparent; }
            QListWidget::item:hover { background:%(card)s; }
            QListWidget::item:selected { background:%(soft)s; border-left:3px solid %(ink)s; color:%(ink)s; }
            """ % c)
            items.setProperty('finderStyled',True)
    items.clear()
    rows=[]
    for k in actions:
        if k in entries:
            label,terms=entries[k]
        else:
            label=tr(k)
            terms=k
        if not query.strip() or matches(query,label+' '+terms):
            visible=norm(label)
            rank=0 if not query.strip() or norm(query)==visible else 1 if matches(query,visible) else 2
            rows.append((rank,k,label))
    for _,k,label in sorted(rows,key=lambda x:x[0]):
        option=QListWidgetItem(label)
        option.setData(Qt.ItemDataRole.UserRole,k)
        items.addItem(option)
    if rows:items.setCurrentRow(0)

def add_destinations(w,actions):
    from settings_views import SECTIONS
    entries={}
    if w.lab_mode or w._requires_chooser():return entries
    def add(section,title,terms,callback):
        key='result/'+str(len(entries))
        entries[key]=(tr(section)+'  /  '+str(title),str(terms))
        actions[key]=callback

    def active(page):
        return not w._close_in_progress and w._stack.currentWidget() is page and page.isVisible()
    def reveal(page,area,lookup):
        def focus():
            if not active(page):return
            widget=lookup()
            if widget is None or not widget.isVisible():return
            area.ensureWidgetVisible(widget,8,6)
            widget.setFocus(Qt.FocusReason.ShortcutFocusReason)
        QTimer.singleShot(0,focus)

    tools=w._tools_page
    def tool(key):
        w.go_page(3)
        if not active(tools):return
        target=next((x.definition for x in tools._resolved_tools if x.definition.id==key),None)
        if target is None:return
        tools.category_combo.setCurrentIndex(0)
        tools.search_edit.setText(target.name)
        reveal(tools,tools.scroll_area,lambda:tools._cards.get(key))

    for item in tools._resolved_tools:
        d=item.definition
        aliases=' '.join((d.name,d.id,d.description,d.category,d.source_folder,''.join(x[:1] for x in d.name.split())))
        add('Tools',tr(d.name),aliases,lambda key=d.id:tool(key))

    mods=w._mods_page
    identity=w._data_settings_identity()
    def mod(key):
        if w._data_settings_identity()!=identity:return
        w.go_page(2)
        def lookup():
            if identity!=w._data_settings_identity():return None
            return next((row for row in mods._rows if (row.mod.id,str(row.mod.path))==key),None)
        if not active(mods):return
        # A previous inventory refresh may still have a deferred scroll restoration.
        mods._restore_scroll_timer.stop()
        reveal(mods,mods._scroll,lookup)
    for m in mods.mods():
        add('Mods',m.name,' '.join((m.id or '',m.name,m.version or '',m.path.name)),
            lambda key=(m.id,str(m.path)):mod(key))

    saves=w._save_migration_page
    def open_save(i):
        w.go_page(w._stack.indexOf(saves))
        if active(saves):saves.sections.setCurrentIndex(i)
    for i in range(saves.sections.count()):
        add('Saves',saves.sections.tabText(i),{0:'backup',1:'archive restore',2:'migration transfer',3:'favorites pilots inventory hangar playthrough manager transfer characters'}.get(i,''),lambda i=i:open_save(i))
    terms=['auto start launch close','faction theme colors background','volume music voice Lyra',
           'hidden accounts profiles client delay','Docker Native Compose','updates data locations uninstall']
    for i,(name,desc) in enumerate(SECTIONS):
        add('Settings',tr(name),name+' '+desc+' '+tr(desc)+' '+terms[i],lambda i=i:w.settings_views.open(i))
    return entries
