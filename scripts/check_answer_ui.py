"""Browser regression fixture. All requests are intercepted, including chat and sign-in."""
from pathlib import Path
from rag_training.pages import page_with_appearance
from playwright.sync_api import sync_playwright, expect
from rag_training.preferences import Preferences
html = page_with_appearance('home.html').replace('data-mode="development"', 'data-mode="supabase"')
state = dict(preferences=Preferences().model_dump(), version=0, instructions_enabled=True)
review_id='00000000-0000-4000-8000-000000000004'
sent=[]
models=dict(error='',revision=0,generation='test:1',vision='',embedding='bge',active_embedding='bge',
            embeddings={'bge':True,'e5':True}, models=[
                dict(name='test:1',size=2000000000,digest='original',approved=False,capabilities=['completion']),
                dict(name='image:1',size=123456789,digest='second',approved=False,capabilities=['completion','vision'])])
def handle(route):
    req=route.request
    path=req.url.split('test.invalid')[-1].split('?')[0]
    if path=='/':
        return route.fulfill(content_type='text/html', body=html)
    if path=='/local':
        return route.fulfill(content_type='text/html', body=page_with_appearance('home.html'))
    if path=='/admin':
        return route.fulfill(content_type='text/html', body=page_with_appearance('admin.html'))
    if path=='/admin/overview':
        return route.fulfill(json=dict(actor='user',role='super_admin',local_models=True,total=1,active=1,free_bytes=0,
            running=0,failed=0,display=dict(version=state['version'],appearance=state['preferences']['appearance'])))
    if path=='/admin/users':
        return route.fulfill(json=[])
    if path=='/admin/models/test':
        assert req.post_data_json=={'model':'test:1'}
        return route.fulfill(json={'elapsed_ms':120})
    if path=='/admin/models':
        if req.method=='POST':
            change=req.post_data_json
            assert change['approved']=={'test:1':'original','image:1':'second'}
            assert change['vision']=='image:1' and change['generation']=='test:1'
            models.update(revision=1,vision='image:1')
            for item in models['models']:
                item['approved']=True
        return route.fulfill(json=models)
    if path.startswith('/v1/preferences'):
        if req.method=='POST':
            assert req.post_data_json['version']==state['version']
            if path.endswith('/appearance'):
                state['preferences']['appearance']=req.post_data_json['appearance']
            elif path.endswith('/workspace'):
                assert req.headers['x-docgems-workspace']=='default'
                state['overrides']=req.post_data_json['overrides']
            else:
                state['preferences']=Preferences(**req.post_data_json.get('preferences',{})).model_dump()
            state['version']+=1
        if req.headers.get('x-docgems-workspace')==review_id:
            return route.fulfill(json={**state,'overrides':{'template':'review'}})
        return route.fulfill(json=state)
    if path=='/ready':
        return route.fulfill(json={'ready':True})
    if path=='/v1/chats':
        return route.fulfill(json=[])
    if path=='/v1/chats/send':
        sent.append(req.post_data_json)
        return route.fulfill(json=dict(chat_id=None,turn_id=None,temporary=True,response={'claims':[{'text':'**Price** <img src=x>','citations':[dict(id='S1',start=1,end=1,file='a.txt',quote='Price')]}],'status':'answered','replay':dict(files=['a.txt'],presentation=sent[-1]['presentation'],answer_mode='quick',mode='hybrid')}))
    if path=='/auth/me':
        return route.fulfill(json=dict(id='user', email='demo@example.org',role='member',display_name='Demo',history_enabled=True))
    if path=='/v1/workspaces':
        return route.fulfill(json=[dict(id=key,name=name,top_k=6,chunk_size=1400,instructions='')
                                   for key,name in [('default','Default'),(review_id,'Contracts')]])
    return route.fulfill(status=503,json={})
with sync_playwright() as pw:
    b=pw.chromium.launch(**({} if Path(pw.chromium.executable_path).exists() else {'channel':'chrome'}))
    p=b.new_page()
    p.set_default_timeout(15000)
    errors=[]
    p.context.grant_permissions(['clipboard-write','clipboard-read'])
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.on('dialog',lambda d:d.accept())
    p.route('**/*',handle)
    for width in (1280,390):
        p.set_viewport_size(dict(width=width,height=844))
        p.goto('https://test.invalid/')
        expect(p.locator('#personalStatus')).to_have_text('Preferences loaded.')
        p.emulate_media(color_scheme='dark', reduced_motion='reduce')
        root=p.locator('html')
        expect(root).to_have_attribute('data-theme','dark')
        expect(root).to_have_attribute('data-motion','reduced')
        p.emulate_media(color_scheme='light', reduced_motion='no-preference')
        p.keyboard.press('Alt+Shift+a')
        p.locator('#displayForm [name=theme]').select_option('dark')
        expect(root).to_have_attribute('data-theme','dark')
        p.keyboard.press('Escape')
        expect(root).to_have_attribute('data-theme','light')
        p.locator('#displayOpen').click()
        for name,value in dict(theme='dark',scale='extra-large',contrast='high',layout='compact').items():
            p.locator(f'#displayForm [name={name}]').select_option(value)
        assert p.locator('#displayDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        p.locator('#displayForm [type=submit]').click()
        expect(p.locator('#displayDialog')).to_be_hidden()
        p.keyboard.press('Alt+Shift+f')
        expect(p.locator('#findChats')).to_be_focused()
        p.locator('#showHistory').click()
        expect(p.locator('#history')).to_be_hidden()
        p.locator('#sessionChat').click()
        p.locator('#kind').select_option('ask')
        p.locator('#terms').fill('Temporary question')
        p.locator('#submit').click()
        expect(p.locator('#status')).to_have_text('This reply was not saved.')
        assert sent[-1]['temporary'] and not state['preferences']['temporary']
        p.locator('#sessionChat').click()
        expect(p.locator('#results')).to_be_empty()
        p.locator('#close').click()
        p.locator('#personalPanel > summary').click()
        p.locator('#personalGuide summary').click()
        expect(p.locator('#personalGuide p').first).to_be_visible()
        assert p.locator('#personalPanel').evaluate('(e)=>e.scrollWidth <= e.clientWidth+1')
        p.locator('[name=tone]').select_option('simple')
        p.locator('[name=answer_mode]').select_option('deep')
        p.locator('[name=temporary]').check()
        p.locator('#personalForm button[type=submit]').click()
        expect(p.locator('#personalStatus')).to_have_text('Preferences saved.')
        p.locator('#spaceDefaults > summary').click()
        expect(p.locator('[data-setting=tone] option').first).to_have_text('Inherit - Simple')
        p.locator('[data-setting=tone]').select_option('auto')
        p.locator('[data-setting=answer_mode]').select_option('balanced')
        p.locator('#defaultsForm [type=submit]').click()
        expect(p.locator('#defaultsStatus')).to_have_text('Workspace defaults saved.')
        assert state['overrides']=={'tone':'auto','answer_mode':'balanced'}
        assert p.locator('#defaultsGrid').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        p.reload()
        expect(p.locator('#defaultsSummary')).to_have_text('2 of 9 settings overridden')
        expect(p.locator('[name=answerMode][value=balanced]')).to_be_checked()
        expect(p.locator('[name=tone]')).to_have_value('simple')
        p.locator('#workspacePicker').select_option(review_id)
        expect(p.locator('#defaultsName')).to_have_text('Contracts')
        expect(p.locator('[data-setting=template]')).to_have_value('review')
        expect(p.locator('[data-setting=tone]')).to_have_value('')
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        p.locator('#workspacePicker').select_option('default')
        expect(p.locator('#defaultsName')).to_have_text('Default')
        expect(p.locator('[data-setting=tone]')).to_have_value('auto')
        if not p.locator('#spaceDefaults').evaluate('e=>e.open'):
            p.locator('#spaceDefaults > summary').click()
        p.locator('#defaultsReset').click()
        p.locator('#defaultsForm [type=submit]').click()
        expect(p.locator('#defaultsSummary')).to_have_text('0 of 9 settings overridden')
        assert state['overrides']=={}
        p.reload()
        expect(p.locator('#personalStatus')).to_have_text('Preferences loaded.')
        expect(root).to_have_attribute('data-scale','extra-large')
        expect(root).to_have_attribute('data-contrast','high')
        expect(root).to_have_attribute('data-theme','dark')
        if not p.locator('#personalPanel').evaluate('el=>el.open'):
            p.locator('#personalPanel > summary').click()
        expect(p.locator('[name=tone]')).to_have_value('simple')
        p.locator('#open').click()
        p.locator('#kind').select_option('ask')
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        assert p.locator('#answerModes').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        p.locator('#answerModes label').first.click()
        p.locator('#customAnswer summary').click()
        p.locator('[data-option=format]').select_option('table')
        p.locator('[data-option=language]').select_option('Hindi')
        p.locator('#terms').fill('Who approves remote work?')
        p.locator('#submit').click()
        expect(p.locator('#status')).to_have_text('This reply was not saved.')
        assert sent[-1]['answer_mode']=='quick'
        expect(p.locator('.answerTable td strong')).to_have_text('Price')
        assert not p.locator('.answerTable img').count()
        p.get_by_text('Copy table',exact=True).click()
        expect(p.locator('#status')).to_have_text('Table copied.')
        assert 'Finding' in p.evaluate("navigator.clipboard.readText()")
        p.locator('.inlineRef').click()
        expect(p.locator('.answerTable blockquote')).to_be_visible()
        p.get_by_text("Simplify",exact=True).click()
        expect(p.locator('.answerTable')).to_have_count(2)
        assert sent[-1]['temporary'] and sent[-1]['files']==['a.txt'] and sent[-1]['presentation']['tone']=='simple'
        assert sent[-1]['question']=='Who approves remote work?'
        assert p.locator('#chatMain').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        p.locator('#kind').select_option('retrieve')
        expect(p.locator('#answerModes')).to_be_hidden()
        p.locator('#close').click()
        p.locator('#open').click()
        p.locator('#kind').select_option('ask')
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        p.locator('#personalReset').click()
        expect(p.locator('#personalStatus')).to_have_text('Defaults restored.')
        expect(p.locator('[name=tone]')).to_have_value('auto')
        p.goto('https://test.invalid/admin')
        expect(p.locator('#directory')).to_contain_text('No results')
        p.locator('#models').click()
        expect(p.locator('#modelHealth')).to_contain_text('Ollama connected')
        expect(p.locator('#workspace')).to_be_hidden()
        p.get_by_role('button',name='Test test:1').click()
        expect(p.locator('#modelResult')).to_contain_text('120 ms')
        p.locator('#modelList input').last.check()
        p.locator('#vision').select_option('image:1')
        p.locator('#saveModels').click()
        expect(p.locator('#modelResult')).to_have_text('Model settings saved.')
        assert p.locator('#modelPanel').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        models['error']='Ollama unavailable'
        p.locator('#refresh').click()
        expect(p.locator('#modelHealth')).to_contain_text('Ollama unavailable')
        expect(p.locator('#saveModels')).to_be_hidden()
        models['error']=''
        p.locator('#people').click()
        expect(p.locator('#directory')).to_contain_text('No results')
        p.locator('#displayOpen').click()
        p.locator('#displayForm [name=layout]').select_option('wide')
        p.locator('#displayForm [type=submit]').click()
        expect(p.locator('#displayDialog')).to_be_hidden()
        assert state['preferences']['appearance']['layout']=='wide'
        p.goto('https://test.invalid/local')
        p.locator('#displayOpen').click()
        expect(p.locator('#displayScope')).to_contain_text('browser only')
        p.locator('#displayForm [name=shortcuts]').uncheck()
        p.locator('#displayForm [name=layout]').select_option('compact')
        p.locator('#displayForm [type=submit]').click()
        p.reload()
        expect(root).to_have_attribute('data-layout','compact')
        p.keyboard.press('Alt+Shift+a')
        expect(p.locator('#displayDialog')).to_be_hidden()
        assert state['preferences']['appearance']['layout']=='wide'
        print(width,errors)
        assert not errors
    b.close()
