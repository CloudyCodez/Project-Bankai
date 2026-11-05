"""Run the same Bankai handlers inside a user-controlled Android service."""
import asyncio,threading,sys,json,importlib.util,urllib.request,time
from pathlib import Path
_thread=None
_loop=None
_task=None
_error=None

def healthy():
    try:
        with urllib.request.urlopen('http://127.0.0.1:11892/health',timeout=.5) as r:
            return json.load(r).get('project')=='Project: Bankai'
    except Exception:return False

def start(directory,mode='custom',profile_id=''):
    global _thread,_error
    if _thread and _thread.is_alive() and healthy():return 'Server ready on this phone'
    if healthy():raise RuntimeError('Another server or ADB reverse owns the local ports. Stop it before starting Hub.')
    if _thread and _thread.is_alive():raise RuntimeError('Server is still starting')
    root=Path(directory)
    (root/'runtime').mkdir(exist_ok=True)
    (root/'runtime/transport.json').write_text(json.dumps({'host':'127.0.0.1'}))
    if mode not in ('custom','vanilla'):raise ValueError('Unknown play mode')
    if profile_id:
        import hub_profiles
        config=hub_profiles.configuration(directory,profile_id)
        if config['mode']!=mode:raise ValueError('Profile does not belong to selected mode')
    else:config={'mode':mode,'skipTutorial':True,'autoMaxBonds':mode=='custom'}
    (root/'runtime/gameplay.json').write_text(json.dumps(config))
    _error=None
    def run():
        global _loop,_task,_error
        module=None
        try:
            sys.path.insert(0,str(root/'server'))
            spec=importlib.util.spec_from_file_location('bankai_phone_server',root/'server/main.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            _loop=asyncio.new_event_loop();asyncio.set_event_loop(_loop)
            _task=_loop.create_task(module.main())
            _loop.run_until_complete(_task)
        except asyncio.CancelledError:pass
        except Exception as exc:
            import traceback
            _error=traceback.format_exc()
            (root/'runtime/phone-error.txt').write_text(_error)
        finally:
            if _loop:
                pending=[task for task in asyncio.all_tasks(_loop) if not task.done()]
                for task in pending:task.cancel()
                if pending:_loop.run_until_complete(asyncio.gather(*pending,return_exceptions=True))
            if module:
                module.DB.close()
                module.SESSIONS.clear()
            if _loop:_loop.close()
            _loop=None;_task=None
    _thread=threading.Thread(target=run,name='BankaiServer',daemon=True);_thread.start()
    for _ in range(100):
        if _error:raise RuntimeError(_error)
        if healthy():return ('Vanilla' if mode=='vanilla' else 'Custom')+' server ready on this phone'
        time.sleep(.1)
    raise RuntimeError('Server did not become healthy')

def stop():
    if _loop and _task:_loop.call_soon_threadsafe(_task.cancel)
    if _thread:_thread.join(timeout=5)
    return 'Server stopped'
