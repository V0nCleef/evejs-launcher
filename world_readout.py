"""Private Authors only. Render the selected world's completed inspection, never a sample."""
from home_panel import Action,label,menu_for
from orbit_i18n import tr,language
from PyQt6.QtCore import QLocale

def format_population(count):
    return QLocale(language()).toString(count)


def setting_status(source):
    return tr({'container':'Container unverified','missing':'No value declared',
               'checking':'Checking settings…'}.get(source,'Settings unverified'))


def feature_text(result, index):
    _, value=result.features[index]
    if value is not None:
        return tr('Enabled' if value else 'Disabled')
    sources=getattr(result,'feature_sources',())
    return setting_status(sources[index] if index<len(sources) else 'unknown')


def context_hint(source):
    if source=='container':
        return tr('Active settings come from the container. Host files cannot verify them.')
    return tr('Configured pilot limit for the next launch. Active pilots may differ.')


class WorldCard(Action):
    def __init__(self,parent,deck):
        super().__init__(parent,deck,'world',self.expand)
        self.available=False
        self.record=None

    def sync(self,scope):
        w=self.deck.host
        self.available=self.deck.station_view and not w._lu_home_strip.isHidden()
        current=w._cfg.get('evejs_root','')
        result=w._lu_page.inspection
        valid=(self.available and current and result.root==current and result.kind in ('current','legacy'))
        self.record=result if valid else None
        version=w._lu_installed_version.text()
        if version=='Living Universe version unavailable':
            version=tr(version)
        self.version=version
        rows=[version]

        reading=getattr(w._lu_page,'scan_active',False)
        if reading:
            valid=False
            self.record=None
            rows.append(setting_status('checking'))
        elif valid:
            if result.population is not None:
                rows.append(tr('{n} configured',n=format_population(result.population)))
            else:
                rows.append(setting_status(result.population_source))
            if result.features and all(v is not None for _,v in result.features):
                rows.append(tr('{n} enabled',n=sum(v is True for _,v in result.features)))
            elif result.features and result.population is not None:
                rows.append(setting_status('unknown'))
        elif self.available and current:
            rows.append(setting_status('unknown'))
        detail=('  ·  '.join(rows[1:]),version) if len(rows)>1 else (version,tr('Manage LU'))
        key=(scope,current,id(self.record),version,w._lu_update_pill.text())
        tooltip=list(rows)
        if self.record and self.record.kind=='current':
            tooltip.append(context_hint(self.record.population_source))
            if self.record.population is not None:
                tooltip.append(self.record.population_source)
        self.configure(tr('Universe overview'),key,self.available,'\n'.join(tooltip),detail)
    def expand(self):
        d=self.deck
        w=d.host
        menu=menu_for(d)
        target=self.identity
        menu.addSection(label(self.version))
        if self.record:
            def edit(index):
                self.sync(d._target())
                if (self.identity==target and self.available and self.isVisible()
                        and not w._close_in_progress and w._lu_page.sandbox_button.isEnabled()):
                    w._edit_lu_options(index)
            count = (format_population(self.record.population) if self.record.population is not None
                     else setting_status(self.record.population_source))
            rows=[(tr('Configured pilots'),count)]
            rows.extend((tr(title),feature_text(self.record,i)) for i,(title,_) in enumerate(self.record.features))
            for i,(title,message) in enumerate(rows):
                action=menu.addAction(label(title+'     '+message+'    ›'),lambda checked=False,n=i:edit(n))
                action.setEnabled(w._lu_page.sandbox_button.isEnabled())
            menu.addAction(tr("Edit sandbox…"),lambda checked=False:edit(0)).setEnabled(w._lu_page.sandbox_button.isEnabled())
        menu.addSeparator()
        def guarded(button):
            self.sync(d._target())
            if self.identity==target and self.available and self.isVisible() and button.isEnabled() and not w._close_in_progress:
                button.click()
        for button in w._orbit_world_actions:
            if button.isHidden() or not button.text():continue
            menu.addAction(label(button.text()),lambda checked=False,b=button:guarded(b)).setEnabled(button.isEnabled())
        self.open(menu)
