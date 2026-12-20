"""Host wrappers and Compose operations retain separate execution boundaries."""
from src.core import host
from src.core.service_status import DockerControlPolicy, RuntimeBackend
from src.core.tool_catalog import resolve_tools, ToolDispatchKind


def test_linux_native_exposes_maintenance_without_enabling_batch_wrappers(monkeypatch):
    monkeypatch.setattr(host, 'IS_LINUX', True)
    tools = resolve_tools(None)
    assert tools[0].definition.id == 'linux-maintenance'
    assert tools[0].actions[0].dispatch_kind is ToolDispatchKind.LINUX_MAINTENANCE
    assert all(not tool.available for tool in tools[1:])


def test_linux_managed_docker_keeps_semantic_tools_and_rejects_windows_wrappers(monkeypatch, tmp_path):
    monkeypatch.setattr(host, 'IS_LINUX', True)
    (tmp_path / 'compose.yaml').write_text('services: {}\n')
    tools = resolve_tools(tmp_path, backend=RuntimeBackend.DOCKER_COMPOSE,
        docker_policy=DockerControlPolicy.MANAGED)
    actions = [action for tool in tools for action in tool.actions]
    assert any(action.dispatch_kind is ToolDispatchKind.DOCKER_COMPOSE for action in actions)
    assert all(action.dispatch_kind is not ToolDispatchKind.NATIVE_WRAPPER for action in actions)
    readonly = resolve_tools(tmp_path, backend=RuntimeBackend.DOCKER_COMPOSE,
        docker_policy=DockerControlPolicy.CONNECT_ONLY)
    assert not any(action.available for tool in readonly for action in tool.actions)


def test_linux_deck_opens_internal_maintenance_and_blocks_batch_buttons(qapp, tmp_path, monkeypatch):
    from src.pages.tools_page import ToolsPage
    from src.core.tool_catalog import supported_tool_definitions

    monkeypatch.setattr(host, 'IS_LINUX', True)
    for definition in supported_tool_definitions():
        wrapper = tmp_path / "tools" / definition.relative_entrypoint
        wrapper.parent.mkdir(parents=True, exist_ok=True)
        wrapper.write_text("@echo off\n", encoding="utf-8")
    for root in ("", str(tmp_path)):
        page = ToolsPage(root)
        requests = []
        page.launch_requested.connect(lambda tool, action: requests.append(
            (tool.definition.id, action.dispatch_kind)))
        page.show()
        qapp.processEvents()
        try:
            assert page.available_count_label.text() == '1 available'
            assert page.visible_tool_ids()[0] == 'linux-maintenance'
            for definition in supported_tool_definitions():
                card = page.card_for(definition.id)
                for button in card.action_buttons.values():
                    assert not button.isEnabled()
                    button.click()
            page.card_for('linux-maintenance').action_buttons['open'].click()
            assert requests == [('linux-maintenance', ToolDispatchKind.LINUX_MAINTENANCE)]
        finally:
            page.close()
            page.deleteLater()
            qapp.processEvents()
