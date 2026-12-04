"""Read display-tab selection across English and existing Chinese state files."""

# Keep the legacy on-disk names so releases prior to localization can still
# restore the selected tab from a file saved by the English edition.
LEGACY_TAB_NAMES = ('栅元信息', '材料信息', '解析与重建报告')

_ENGLISH_TABS = ('Cell Information', 'Material Information', 'Parse and Rebuild Report')


def restored_tab_index(state, tabs):
    name = state.get('lower_tab_name')
    if name:
        for index in range(tabs.count()):
            if tabs.tabText(index) == name:
                return index
        if name in LEGACY_TAB_NAMES:
            return LEGACY_TAB_NAMES.index(name)
        if name in _ENGLISH_TABS:
            return _ENGLISH_TABS.index(name)
        return 0
    tab = state.get('lower_tab',0)
    return tab+1 if 'left_panel_sizes' not in state and tab>0 else tab
