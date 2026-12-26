"""Browser regression fixture. All requests are intercepted, including chat and sign-in."""
from hashlib import sha256
from pathlib import Path
from rag_training.pages import page_with_appearance
from playwright.sync_api import sync_playwright, expect
from rag_training.preferences import Preferences
html = page_with_appearance('home.html').replace('data-mode="development"', 'data-mode="supabase"')
state = dict(preferences=Preferences().model_dump(), version=0, instructions_enabled=True)
review_id='00000000-0000-4000-8000-000000000004'
sent=[]
indexed=[]
session=dict(id='user',role='user',display_name='Demo User',session_id='browser-id',expires_in=3600)
signouts=[]
models=dict(error='',revision=0,generation='test:1',vision='',embedding='bge',active_embedding='bge',
            embeddings={'bge':True,'e5':True}, models=[
                dict(name='test:1',size=2000000000,digest='original',approved=False,capabilities=['completion']),
                dict(name='image:1',size=123456789,digest='second',approved=False,capabilities=['completion','vision'])])
notice_options=dict(inbox_documents=True,email_documents=False,email_security=True,email_invitations=True)
notice={'seen':False}
def handle(route):
    req=route.request
    path=req.url.split('test.invalid')[-1].split('?')[0]
    if path=='/':
        return route.fulfill(content_type='text/html', body=html)
    if path=='/local':
        return route.fulfill(content_type='text/html', body=page_with_appearance('home.html'))
    if path=='/password':
        return route.fulfill(content_type='text/html',body=html.replace('data-mode="supabase"','data-mode="production"'))
    if path.startswith('/v1/notifications'):
        if path.endswith('/read'):
            notice['seen']=True
        elif path.endswith('/preferences'):
            notice_options.update(req.post_data_json)
        return route.fulfill(json=dict(items=[dict(id='fixture',title='Welcome to DocGems',text='Your inbox',
            created_at='2026-01-01T09:00:00Z',seen=notice['seen'])],preferences=notice_options,
            more=False,unread=int(not notice['seen']),email=True,invitations=True))
    if path=='/auth/login':
        session.update(ended=False,role='user',expires_in=3600)
        return route.fulfill(json={'signed_in':True})
    if path=='/admin':
        return route.fulfill(content_type='text/html', body=page_with_appearance('admin.html'))
    if path=='/admin/operations':
        from rag_training.operations import Limits
        return route.fulfill(json=dict(enabled=True,email=False,backups=True,requested=False,backup={},
            latest={},limits=Limits().model_dump(),active={},history=[],timings={}))
    if path=='/admin/overview':
        return route.fulfill(json=dict(actor='user',role='super_admin',local_models=True,total=1,active=1,free_bytes=0,
            running=0,failed=0,display=dict(version=state['version'],appearance=state['preferences']['appearance'])))
    if path=='/admin/users':
        return route.fulfill(json=[])
    if path in ('/auth/history','/admin/audit'):
        alias='00000000-0000-4000-8000-000000000005'
        return route.fulfill(json=[dict(action='login',actor=alias,target=alias,
            occurred_at='2026-12-25T12:00:00Z',outcome='allowed',
            details=dict(browser='Firefox',platform='Windows',device='Desktop',alert='Different browser or device'))])
    if path.startswith('/admin/audit/identity/'):
        return route.fulfill(json=dict(display_name='Demo',email='demo@example.org'))
    if path=='/admin/audit/export':
        assert 'event=login' in req.url and 'kind=csv' in req.url
        return route.fulfill(content_type='text/csv',body='action\nlogin')
    if path=='/admin/models/test':
        assert req.post_data_json=={'model':'test:1'}
        return route.fulfill(json={'elapsed_ms':120})
    if path=='/admin/models':
        if req.method=='POST':
            change=req.post_data_json
            assert change['routing']==dict(enabled=True,allow_selection=False,fallback=True,preferred={'quick':'test:1'})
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
    if path=='/v1/documents':
        return route.fulfill(json=dict(revision='fixture',limits=dict(files=6,file=100000,batch=300000),
            chunks=len(indexed),documents=[dict(name=n,id=sha256(n.encode()).hexdigest(),present=True,chunks=1,versions=[],size=2048,modified=1760000000) for n in indexed]))
    if path=='/v1/documents/upload':
        assert req.headers['x-docgems-workspace']=='default' and req.headers['x-document-upload']=='1'
        indexed[:]=['first.txt','second.txt']
        return route.fulfill(status=202,json=dict(id='job'))
    if path=='/v1/documents/job':
        return route.fulfill(json=dict(id='job',percent=100,state='complete',stats=dict(embedded=2,reused=0)))
    if path=='/v1/documents/analyze':
        assert req.post_data_json['files']==indexed
        cells=[[dict(file=n,quote='Leave: '+v,value=v,start=1,end=1)] for n,v in zip(indexed,['10 days','20 days'])]
        return route.fulfill(json=dict(columns=indexed,rows=[dict(topic='Leave',status='Possible conflict',cells=cells)]))
    if path=='/v1/models':
        return route.fulfill(json={'models':['test:1']})
    if path=='/v1/chats':
        return route.fulfill(json=[])
    if path=='/v1/chats/send':
        sent.append(req.post_data_json)
        if sent[-1]['question']=='Compare leave':
            assert sent[-1]['files']==indexed
            claims=[dict(text=v,citations=[dict(id='S'+str(i),file=f,start=1,end=1,quote=v)])
                    for i,(f,v) in enumerate(zip(indexed,['Leave: 18 days','Leave: 21 days']),1)]
            return route.fulfill(json=dict(chat_id=None,turn_id=None,temporary=True,
                response=dict(status='answered',claims=claims,evidence_confidence='direct',replay=dict(files=indexed))))
        if sent[-1]['question']=='policy regression':
            result={'claims':[], 'status':'insufficient_evidence','review':{'reason':'conflicting_amounts'},
                    'passages':[dict(id='S1',file='a.txt',start=1,end=1,text='Policy requires approval.')]}
            return route.fulfill(json=dict(chat_id=None,turn_id=None,temporary=True,
                                           response=[] if sent[-1]['action']=='retrieve' else result))
        return route.fulfill(json=dict(chat_id=None,turn_id=None,temporary=True,response={'evidence_confidence':'partial','claims':[{'text':'**Price** <img src=x>','citations':[dict(id='S1',start=1,end=1,file='a.txt',quote='Price')]}],'status':'answered','replay':dict(files=['a.txt'],presentation=sent[-1]['presentation'],answer_mode='quick',mode='hybrid')}))
    if path in ('/auth/logout','/auth/logout-all'):
        assert req.method=='POST' and req.headers['x-docgems-session']==session['session_id']
        if '/password' not in req.headers.get('referer',''):
            assert req.headers['x-docgems-account']=='user'
        signouts.append(path)
        session['ended']=True
        return route.fulfill(json={'signed_in':False})
    if path in ('/auth/me','/auth/session'):
        if session.get('ended'):
            return route.fulfill(status=401,json={})
        return route.fulfill(json=dict(session,email='demo@example.org',history_enabled=True))
    if path=='/v1/workspaces':
        return route.fulfill(json=[dict(id=key,name=name,top_k=6,chunk_size=1400,instructions='')
                                   for key,name in [('default','Default'),(review_id,'Contracts')]])
    return route.fulfill(status=503,json={})
if __name__ == "__main__":
    pw=sync_playwright().start()
    b=pw.chromium.launch(**({} if Path(pw.chromium.executable_path).exists() else {'channel':'chrome'}))
    context=b.new_context()
    p=context.new_page()
    p.set_default_timeout(15000)
    errors=[]
    p.context.grant_permissions(['clipboard-write','clipboard-read'])
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.on('dialog',lambda d:d.accept())
    p.route('**/*',handle)
    for width in (1280,390):
        session.update(ended=False,role='user',expires_in=3600)
        p.set_viewport_size(dict(width=width,height=844))
        p.goto('https://test.invalid/')
        expect(p.locator('#personalStatus')).to_have_text('Preferences loaded.')
        expect(p.locator('#headerLogout')).to_be_visible()
        expect(p.locator('#accountInitials')).to_have_text('DU')
        p.locator('#accountToggle').click()
        notice.update(seen=False)
        notice_options.update(email_documents=False)
        p.locator('#menuNotices').click()
        expect(p.locator('#noticeList')).to_contain_text('Welcome to DocGems')
        p.locator('#noticeRead').click()
        expect(p.locator('#noticeStatus')).to_have_text('0 unread')
        p.locator('#noticeSettings summary').click()
        p.locator('#noticeForm [name=email_documents]').check()
        p.locator('#noticeForm button').click()
        expect(p.locator('#noticeStatus')).to_contain_text('Preferences saved')
        assert notice_options['email_documents']
        p.locator('#noticeClose').click()
        p.locator('#accountToggle').click()
        p.locator('#menuActivity').click()
        expect(p.locator('#activityRows')).to_contain_text('Firefox')
        expect(p.locator('#activityRows')).to_contain_text('Different browser')
        p.locator('#activityClose').click()
        p.locator('#accountToggle').press('ArrowDown')
        expect(p.locator('#menuProfile')).to_be_focused()
        expect(p.locator('#menuAdmin')).to_be_hidden()
        p.keyboard.press('Escape')
        expect(p.locator('#accountToggle')).to_be_focused()
        p.locator('#accountToggle').click()
        assert p.locator('#accountSheet').evaluate('e=>e.getBoundingClientRect().left>=0 && e.getBoundingClientRect().right<=innerWidth')
        p.locator('#menuPreferences').click()
        expect(p.locator('#personalPanel')).to_have_attribute('open','')
        p.locator('#personalPanel > summary').click()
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
        indexed.clear()
        p.locator('#attachFiles').set_input_files([dict(name=name,mimeType='text/plain',buffer=b'fixture')
            for name in ('first.txt','second.txt','skip.txt')])
        p.get_by_text('Remove skip.txt',exact=True).click()
        p.locator('#attachSubmit').click()
        expect(p.locator('#attachmentStatus')).to_contain_text('Indexed and attached 2')
        p.locator('#reviewControls summary').click()
        for button in ('matrix','conflicts'):
            p.locator('#'+button).click()
            expect(p.locator('#reviewOutput .conflictFlag')).to_have_text('Possible conflict')
            expect(p.locator('#reviewOutput details')).to_have_count(2)
        with p.expect_download() as comparison:
            p.get_by_text('Download CSV',exact=True).click()
        assert 'Leave: 10 days' in comparison.value.path().read_text(encoding='utf8')
        assert p.locator('#chatMain').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        p.get_by_label('Remove second.txt from chat').click()
        expect(p.locator('#matrix')).to_be_disabled()
        p.locator('#chooseIndexed').click()
        p.locator('#indexedChoices input').last.check()
        p.get_by_text('Done',exact=True).last.click()
        expect(p.locator('#matrix')).to_be_enabled()
        p.locator('#kind').select_option('ask')
        p.locator('#terms').fill('Compare leave')
        p.locator('#submit').click()
        expect(p.locator('.answerBody strong').first).to_have_text('first.txt')
        expect(p.locator('.answerBody strong').last).to_have_text('second.txt')
        p.locator('#allFiles').click()
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        assert p.locator('#answerModes').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        p.locator('#answerModes label').first.click()
        p.locator('#customAnswer summary').click()
        p.locator('#localModel').select_option('test:1')
        p.locator('[data-option=format]').select_option('table')
        p.locator('[data-option=language]').select_option('Hindi')
        p.locator('#terms').fill('Who approves remote work?')
        p.locator('#submit').click()
        expect(p.locator('#status')).to_have_text('This reply was not saved.')
        assert sent[-1]['local_model']=='test:1'
        expect(p.locator('#localModel')).to_have_value('')
        assert sent[-1]['answer_mode']=='quick'
        expect(p.locator('.answerTable td strong')).to_have_text('Price')
        assert not p.locator('.answerTable img').count()
        expect(p.locator('.answerTable .claimSupport')).to_contain_text('Reworded claim')
        p.get_by_text('Copy table',exact=True).click()
        expect(p.locator('#status')).to_have_text('Table copied.')
        assert 'Finding' in p.evaluate("navigator.clipboard.readText()")
        p.locator('.answerTable .inlineRef').click()
        expect(p.locator('.answerTable blockquote')).to_be_visible()
        p.get_by_text("Simplify",exact=True).last.click()
        expect(p.locator('.answerTable')).to_have_count(2)
        assert sent[-1]['temporary'] and sent[-1]['files']==['a.txt'] and sent[-1]['presentation']['tone']=='simple'
        assert sent[-1]['question']=='Who approves remote work?'
        assert p.locator('#chatMain').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        p.locator('#terms').fill('policy regression')
        p.locator('#submit').click()
        expect(p.get_by_text('Policy requires approval.',exact=True)).to_be_visible()
        expect(p.get_by_text('No verified answer.',exact=False)).to_be_visible()
        expect(p.locator('.reviewNote')).to_contain_text('conflicting values')
        p.locator('#kind').select_option('retrieve')
        expect(p.locator('#answerModes')).to_be_hidden()
        p.locator('#terms').fill('policy regression')
        p.locator('#submit').click()
        expect(p.get_by_text('No results. Check the workspace',exact=False)).to_be_visible()
        assert sent[-1]['action']=='retrieve'
        p.locator('#close').click()
        p.locator('#open').click()
        p.locator('#kind').select_option('ask')
        expect(p.locator('[name=answerMode][value=deep]')).to_be_checked()
        p.locator('#personalReset').click()
        expect(p.locator('#personalStatus')).to_have_text('Defaults restored.')
        expect(p.locator('[name=tone]')).to_have_value('auto')
        session['role']='super_admin'
        p.goto('https://test.invalid/admin')
        expect(p.locator('#headerLogout')).to_be_visible()
        p.locator('#accountToggle').click()
        expect(p.locator('#accountRole')).to_have_text('Super admin')
        p.keyboard.press('Escape')
        expect(p.locator('#directory')).to_contain_text('No results')
        p.locator('#operations').click()
        expect(p.locator('#directory')).to_contain_text('Backup and recovery')
        expect(p.get_by_role('button', name='Request backup')).to_be_visible()
        expect(p.locator('#pager')).to_be_hidden()
        p.locator('#audit').click()
        expect(p.locator('#directory')).to_contain_text('Different browser')
        p.locator('#auditFilters [name=event]').fill('login')
        p.get_by_text('Apply filters',exact=True).click()
        p.get_by_text('Identify actor',exact=True).click()
        expect(p.locator('#directory')).to_contain_text('demo@example.org')
        with p.expect_download() as download:
            p.locator('#auditCSV').click()
        assert download.value.suggested_filename=='docgems-audit.csv'
        assert p.locator('#auditFilters').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        p.locator('#models').click()
        expect(p.locator('#modelHealth')).to_contain_text('Ollama connected')
        expect(p.locator('#workspace')).to_be_hidden()
        p.get_by_role('button',name='Test test:1').click()
        expect(p.locator('#modelResult')).to_contain_text('120 ms')
        p.locator('#modelList input').last.check()
        p.locator('#vision').select_option('image:1')
        p.locator('#route-enabled').check()
        p.locator('#prefer-quick').select_option('test:1')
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
        second=p.context.new_page()
        second.route('**/*',handle)
        second.goto('https://test.invalid/')
        expect(second.locator('#headerLogout')).to_be_visible()
        p.locator('#headerLogout').click()
        expect(p.locator('#google')).to_be_visible()
        expect(second.locator('#sessionText')).to_contain_text('Signed out in another tab')
        second.close()
        assert signouts[-1]=='/auth/logout'
        session.update(role='admin',ended=False,expires_in=119)
        p.goto('https://test.invalid/')
        expect(p.locator('#sessionText')).to_contain_text('two minutes')
        p.locator('#accountToggle').click()
        expect(p.locator('#menuAdmin')).to_be_visible()
        p.locator('#logoutEverywhere').click()
        expect(p.locator('#sessionText')).to_contain_text('all devices')
        assert signouts[-1]=='/auth/logout-all'
        p.goto('https://test.invalid/password')
        p.locator('#open').click()
        p.locator('#username').fill('demo')
        p.locator('#password').fill('fixture-password')
        p.locator('#signIn').click()
        p.locator('#accountToggle').click()
        expect(p.locator('#menuProfile')).to_be_hidden()
        expect(p.locator('#menuPrivacy')).to_be_hidden()
        p.locator('#headerLogout').click()
        expect(p.locator('#sessionText')).to_have_text('Signed out of DocGems.')
        session.update(ended=False,expires_in=1)
        p.goto('https://test.invalid/')
        expect(p.locator('#sessionText')).to_contain_text('two minutes')
        session['ended']=True
        expect(p.locator('#sessionText')).to_contain_text('session expired')
        expect(p.locator('#accountTools')).to_be_hidden()
        p.goto('https://test.invalid/local')
        expect(p.locator('#accountTools')).to_be_hidden()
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
    context.close()
    b.close()

    pw.stop()
