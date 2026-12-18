"""One cancellable check before constructing any single or group launch."""
from PyQt6.QtCore import QObject,QRunnable,QThreadPool,Qt,pyqtSignal,pyqtSlot
from .launcher import require_client_endpoints_ready
from ..widgets.localized_dialogs import LocalizedMessageBox as Message
from ..i18n import current_language

_PROMPTS={
'en':'Game or Proxy is not ready. Start the server and wait for both services before launching clients.',
'nl':'Game of Proxy is nog niet klaar. Start de server en wacht op beide diensten voordat je clients start.',
'de':'Game oder Proxy ist noch nicht bereit. Starte den Server und warte auf beide Dienste, bevor du Clients startest.',
'fr':'Game ou Proxy est indisponible. Démarrez le serveur et attendez les deux services avant de lancer les clients.',
'ru':'Game или Proxy не готов. Запустите сервер и дождитесь готовности обоих сервисов перед запуском клиентов.',
'zh_CN':'游戏服务或代理尚未就绪。请启动服务器并等待两项服务就绪后再启动客户端。',
'ja':'ゲームまたはプロキシの準備ができていません。サーバーを起動し、両方の準備が整ってからクライアントを起動してください。',
'ko':'게임 또는 프록시가 준비되지 않았습니다. 서버를 시작하고 두 서비스가 모두 준비된 후 클라이언트를 실행하세요.'}

def scope(w):
    return (w._data_settings_identity(), w._settings_generation,w._monitor_generation,
            w._cfg.get('client_path'),w._cfg.get('proxy_url'))

def current(w,expected):
    return (not w._close_in_progress and scope(w)==expected and not w._lifecycle_active()
            and w._launch_queue is None and w._client_launch_thread is None and not w._data_load_error)

class Signals(QObject):
    done=pyqtSignal(bool)

class Probe(QRunnable):
    def __init__(self,context,signals):
        super().__init__()
        self.context=context
        self.signals=signals

    def run(self):
        try:
            require_client_endpoints_ready(self.context)
        except Exception:
            self.signals.done.emit(False)
        else:
            self.signals.done.emit(True)

class Request(QObject):
    def __init__(self,w,context,expected,callback):
        super().__init__(w)
        self.context=context
        self.expected=expected
        self.callback=callback

    @pyqtSlot(bool)
    def finish(self,healthy):
        w=self.parent()
        self.deleteLater()
        if w is None or getattr(w,'_client_gate',None) is not self:return
        w._client_gate=None
        if not current(w,self.expected):return
        context,_=w._resolve_client_launch_context()
        if not context or context!=self.context:return
        if not healthy:
            Message.information(w,'EveJS',_PROMPTS.get(current_language(),_PROMPTS['en']))
            return
        self.callback()

def begin(w,expected,callback):
    if getattr(w,'_client_gate',None) is not None or not current(w,expected):return False
    context,reason=w._resolve_client_launch_context()
    if context is None:
        if w._docker_mode():w._docker_unavailable(reason)
        else:Message.warning(w,'EveJS',reason)
        return False
    request=Request(w,context,expected,callback)
    signals=Signals()
    request.signals=signals
    signals.done.connect(request.finish,Qt.ConnectionType.QueuedConnection)
    w._client_gate=request
    try:
        QThreadPool.globalInstance().start(Probe(context,signals))
    except Exception:
        w._client_gate=None
        request.deleteLater()
        raise
    return True
