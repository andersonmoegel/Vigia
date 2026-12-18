import tkinter as tk
from tkinter import ttk
import subprocess as sp, os,time,json,csv,re,threading,queue,ipaddress
from pathlib import Path
from collections import deque
import shutil
import sys,sqlite3,datetime as dt,hashlib,statistics,urllib.request,ctypes.wintypes as wt
from tkinter import filedialog
from pathlib import Path
frozen=getattr(sys,'frozen',False)
source=Path(sys.executable if frozen else __file__).resolve()
base=source.parent
base.mkdir(exist_ok=True,parents=True)
def loadfile(file,default):
    try:return json.loads(file.read_text(encoding='utf8'))
    except Exception:return default
prefs=base/'Preferencias.json'
defaults=dict(mode='Essencial',compactnav=False,welcomed=False,nickname='',motion=True,theme='Escuro',interval=5,cpu=90,ram=90,disk=90,native=True,schedule='',favorites=[],cards=['proc','svc','tcp','arp'],ping=False,lastcheck='')
cfg={**defaults,**loadfile(prefs,{})}
def savecfg():
    tmp=prefs.with_suffix('.tmp');tmp.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf8');tmp.replace(prefs)
def commandline():
    return sp.list2cmdline([str(source)] if frozen else [str(Path(sys.executable).with_name('pythonw.exe')),str(source)])
if frozen and ('--install' in sys.argv or source.stem.lower().startswith('instalar')):
    import tkinter.messagebox as mb
    setup=tk.Tk();setup.withdraw()
    dest=Path(os.environ['USERPROFILE'])/'AppData/Local/Programs/Vigia'
    if mb.askyesno('Instalar Vigia',f'Instalar o Vigia para sua conta em {dest} e criar atalhos na Área de Trabalho e no menu Iniciar? Uma instalação anterior será atualizada.'):
        try:
            dest.mkdir(parents=True,exist_ok=True);exe=dest/'Vigia.exe'
            shutil.copy2(source,exe)
            env=dict(os.environ,VIGIA_EXE=str(exe))
            code="""$ErrorActionPreference='Stop';$w=New-Object -ComObject WScript.Shell;foreach($k in 'Desktop','Programs'){$p=Join-Path $w.SpecialFolders.Item($k) 'Vigia.lnk';$s=$w.CreateShortcut($p);$s.TargetPath=$env:VIGIA_EXE;$s.WorkingDirectory=Split-Path $env:VIGIA_EXE;$s.Save()}"""
            sp.run([os.environ['SystemRoot']+'/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-Command',code],env=env,check=True,creationflags=sp.CREATE_NO_WINDOW)
            sp.Popen([str(exe)],env=dict(env,PYINSTALLER_RESET_ENVIRONMENT='1'))
        except Exception as exc:mb.showerror('Instalação',str(exc))
    sys.exit()


log=base/'Eventos.jsonl'
system=Path(os.environ['SystemRoot'])/'System32'
def run(name,*args):
    return sp.check_output([str(system/name),*args],creationflags=sp.CREATE_NO_WINDOW,stderr=sp.DEVNULL,timeout=10).decode('utf8','replace')
def ps(cmd):
    return json.loads(run('WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-Command',"[Console]::OutputEncoding=[Text.Encoding]::UTF8;"+cmd.strip()+" | ConvertTo-Json -Compress"))
net=r"""
$n=[Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {$_.OperationalStatus -eq 1 -and $_.GetIPProperties().GatewayAddresses.Count} | Select-Object -First 1
if(!$n){exit 1}
$p=$n.GetIPProperties()
$s=$n.GetIPv4Statistics()
[pscustomobject]@{speed=$n.Speed;wifi=($n.NetworkInterfaceType -eq "Wireless80211");mac=$n.GetPhysicalAddress().ToString();name=$n.Name;ip=($p.UnicastAddresses | Where-Object {$_.Address.AddressFamily -eq 'InterNetwork'} | Select-Object -First 1).Address.IPAddressToString;gw=($p.GatewayAddresses.Address.IPAddressToString -join '  ');rx=$s.BytesReceived;tx=$s.BytesSent}
"""
security=r"""
$f='Indisponível';$a=$f
try{$x=Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop;if($x){if($x | Where-Object {$_.Enabled -ne 'True'}){$f='Revisar perfis'}else{$f='Perfis ativos'}}}catch{}
try{$m=Get-MpComputerStatus -ErrorAction Stop;if($m.RealTimeProtectionEnabled){$a='Tempo real ativo'}elseif($null -ne $m.RealTimeProtectionEnabled){$a='Tempo real inativo'}}catch{}
[pscustomobject]@{fw=$f;av=$a}
"""
def attempt(fn,*args):
    try:return fn(*args)
    except Exception:return None
def neighbors(ip):
    data=run('arp.exe','-a','-N',ip)
    if ip not in data: return None
    return {i:m.lower() for i,m in re.findall(r'(?m)^\s*([\d.]+)\s+([\da-fA-F-]{17})',data) if not int(m[:2],16)&1 and m!='00-00-00-00-00-00'}
def sockets():
    rows=[s.split() for s in run('netstat.exe','-ano').splitlines() if s.strip().startswith(('TCP','UDP'))]
    if not rows:return None,None
    names={r[1]:r[0] for r in csv.reader((attempt(run,'tasklist.exe','/fo','csv','/nh') or '').splitlines()) if len(r)>=2}
    con=[];ports=[]
    for row in rows:
        proto,local,remote,*rest=row
        proc=names.get(rest[-1],'PID '+rest[-1])
        org=organization('ports',(proc,proto,local,rest[-1]))
        if proto=='UDP' or remote.endswith(':0'):
            ports.append((proc,proto,local,rest[-1]))
        else:
            addr=remote.rsplit(':',1)[0].strip('[]')
            if not ipaddress.ip_address(addr).is_loopback:con.append((proc,local,remote,' '.join(rest[:-1]),org))
    return sorted(con),sorted(ports)

import socket,ctypes as ct,getpass,http.client,webbrowser
from tkinter import messagebox,simpledialog
from concurrent.futures import ThreadPoolExecutor
def sessions():
    w=ct.WinDLL('wtsapi32')
    class Entry(ct.Structure):
        _fields_=[('id',ct.c_ulong),('station',ct.c_wchar_p),('state',ct.c_int)]
    p=ct.POINTER(Entry)();count=ct.c_ulong()
    if not w.WTSEnumerateSessionsW(None,0,1,ct.byref(p),ct.byref(count)):raise OSError()
    rows=[]
    def field(i,k):
        b=ct.c_void_p();size=ct.c_ulong()
        if not w.WTSQuerySessionInformationW(None,i,k,ct.byref(b),ct.byref(size)):return ''
        try:return ct.wstring_at(b) if b.value else ''
        finally:w.WTSFreeMemory(b)
    try:
        for i in range(count.value):
            e=p[i];name=field(e.id,5)
            if name and not name.upper().startswith(('DWM-','UMFD-')):rows.append((name,field(e.id,7),{0:'Ativa',1:'Conectada',4:'Desconectada'}.get(e.state,'Outra'),e.station or 'Local',e.id,field(e.id,10) or '—'))
    finally:w.WTSFreeMemory(p)
    return rows or None
vendors={'chatgpt':'OpenAI','codex':'OpenAI','chrome':'Google','googleupdate':'Google','firefox':'Mozilla','whatsapp':'Meta','whatsapp.root':'Meta','spotify':'Spotify','spotifylauncher':'Spotify','discord':'Discord','steam':'Valve','slack':'Slack','zoom':'Zoom','brave':'Brave Software','python':'Python Software Foundation','pythonw':'Python Software Foundation','vlc':'VideoLAN','adobe acrobat':'Adobe'}
vendors.update(dict.fromkeys('msedge msedgewebview2 explorer msmpeng windefend svchost wuauserv spooler spoolsv smartscreen powershell pwsh ms-teams onedrive searchhost dwm runtimebroker startmenuexperiencehost shellexperiencehost memorycompression taskhostw securityhealthservice'.split(),'Microsoft'))
orgpages={'svc','proc','tcp','ports','tips'}
service_org={};process_org={}
def company(name,meta=None):
    key=str(name).casefold().removesuffix('.exe')
    value=' '.join(str(meta or '').split())
    if value and value.casefold() not in ('unknown','n/a','-','none'):return value
    return vendors[key]+' *' if key in vendors else 'Não identificada'
def organization(k,row):
    if k=='svc':return service_org.get(row[1],company(row[1]))
    if k=='tips' and row[0]=='Serviço':return service_org.get(row[1],company(row[1]))
    if k=='tips' and row[0]=='Sessão SMB':return '—'
    name=row[1] if k=='tips' else row[0]
    if k=='tcp' and len(row)>4:return row[4]
    pid=str(row[1] if k=='proc' else row[3] if k=='ports' else '')
    match=process_org.get(pid)
    if match:
        label,org=match
        if str(name).casefold().removesuffix('.exe')==label.casefold() or name=='PID '+pid:return org
    return company(name)
def services():
    return ps(r"""$ErrorActionPreference='Stop'
function ReadCompany($name){
 try{
  $key='HKLM:\SYSTEM\CurrentControlSet\Services\'+$name
  $file=(Get-ItemProperty -LiteralPath ($key+'\Parameters') -Name ServiceDll -ErrorAction SilentlyContinue).ServiceDll
  if(!$file){
    $path=(Get-ItemProperty -LiteralPath $key -Name ImagePath).ImagePath
    if($path -match '^\s*"?(.+?\.exe)(?:"|\s|$)'){$file=$Matches[1]}
    if($file -match 'svchost\.exe$'){return}
  }
  if(!$file){return}
  $file=[Environment]::ExpandEnvironmentVariables($file)
  if($file -match '^[A-Za-z]:\\' -and ([IO.DriveInfo]::new($file.Substring(0,3))).DriveType -eq 'Fixed'){
    return [Diagnostics.FileVersionInfo]::GetVersionInfo($file).CompanyName
  }
 }catch{}
}
$list=@(Get-Service | Where-Object {$_.Status -eq 'Running'} | Sort-Object DisplayName | ForEach-Object {[pscustomobject]@{name=$_.Name;title=$_.DisplayName;can=$_.CanStop;vendor=$(ReadCompany $_.Name)}}); [pscustomobject]@{items=$list}""")['items']
def shares():
    return ps("""$ErrorActionPreference='Stop'; [pscustomobject]@{items=@(Get-SmbSession | Select-Object ClientComputerName,ClientUserName,NumOpens,@{n='sid';e={$_.SessionId.ToString()}})}""")['items']
def classify(name):
    for pattern,typ in [('iphone|android|galaxy|redmi|moto|pixel','Celular'),('ipad|tablet','Tablet'),('tv|chromecast|roku','TV'),('printer|epson|brother|laserjet','Impressora'),('desktop|laptop|macbook|notebook','Computador'),('router|gateway','Roteador')]:
        if re.search(pattern,name,re.I):return typ
    return 'Desconhecido'
def measure():
    h=http.client.HTTPSConnection('speed.cloudflare.com',timeout=15)
    def transfer(method,size):
        path='/__down?bytes='+str(size) if method=='GET' else '/__up'
        body=None if method=='GET' else bytes(size)
        start=time.perf_counter()
        h.request(method,path,body,{'Cache-Control':'no-cache','Content-Type':'application/octet-stream'})
        resp=h.getresponse();data=resp.read(size+1024)
        dt=time.perf_counter()-start
        if not 200<=resp.status<300 or (method=='GET' and len(data)!=size):raise OSError()
        return size*8/1e6/dt
    try:
        transfer('GET',10000)
        return transfer('GET',15000000),transfer('POST',5000000)
    finally:h.close()
def quote(s):return "'"+s.replace("'","''")+"'"
def action(code):
    return ps("$ErrorActionPreference='Stop';"+code+"; [pscustomobject]@{ok=$true}")['ok']
import shutil,platform
kernel=ct.windll.kernel32
kernel.GetTickCount64.restype=ct.c_ulonglong
def session_id():
    s=ct.c_ulong()
    return s.value if kernel.ProcessIdToSessionId(os.getpid(),ct.byref(s)) else None
sid=session_id()
def identity():
    size=ct.c_ulong(256);buf=ct.create_unicode_buffer(256)
    return buf.value if ct.windll.advapi32.GetUserNameW(buf,ct.byref(size)) else getpass.getuser()
account=identity()
def idle():
    v=(ct.c_ulong*2)(8,0)
    if ct.windll.user32.GetLastInputInfo(ct.byref(v)):return ((kernel.GetTickCount64()-v[1])%2**32)//1000
def duration(s):
    if s is None:return '—'
    if s<60:return f'{s} s'
    if s<3600:return f'{s//60} min'
    return f'{s//3600} h {s//60%60:02} min'
def vitals():
    memory=(ct.c_ulonglong*8)();memory[0]=64
    ram=None
    if kernel.GlobalMemoryStatusEx(ct.byref(memory)):ram=(memory[1]-memory[2],memory[1])
    times=[ct.c_ulonglong() for _ in range(3)]
    cpu=None
    if kernel.GetSystemTimes(*[ct.byref(t) for t in times]):cpu=(times[0].value,times[1].value+times[2].value)
    return ram,cpu,attempt(shutil.disk_usage,system.anchor)
def processes():
    return ps("""$own=$PID;[pscustomobject]@{items=@(Get-Process | Where-Object {$_.Id -gt 0 -and $_.Id -ne $own} | ForEach-Object {[pscustomobject]@{id=$_.Id;vendor=$(try{$_.Company}catch{});name=$_.ProcessName;sid=$_.SessionId;mem=$_.WorkingSet64;cpu=$_.CPU;window=($_.MainWindowHandle -ne 0);born=$_.StartTime.ToFileTimeUtc().ToString()} })}""".replace('$_.StartTime.ToFileTimeUtc().ToString()','$(if($_.StartTime){$_.StartTime.ToFileTimeUtc().ToString()})'))['items']
apps={'spotify':'Interrompe a reprodução de áudio.','steam':'Verifique jogos abertos e downloads.','epicgameslauncher':'Verifique jogos e atualizações.','discord':'Encerra a janela e pode interromper chamadas.','slack':'Confira chamadas e mensagens pendentes.','zoom':'Verifique se há reunião em andamento.','ms-teams':'Verifique reuniões e chamadas.','chrome':'Salve formulários e confira downloads e abas.','firefox':'Confira abas, formulários e downloads.','msedge':'Confira abas e downloads.','vlc':'Interrompe a reprodução ou gravação.','whatsapp':'Confira chamadas e transferências.'}
optional={'xblgamesave':'A sincronização de jogos do Xbox pode parar.','xboxnetapisvc':'Pode interromper jogos online do Xbox.','fax':'Envio e recebimento de fax ficam indisponíveis.','mapsbroker':'Atualizações de mapas offline ficam suspensas.','wmpnetworksvc':'Interrompe o compartilhamento de mídia.','xblAuthManager'.lower():'Pode encerrar a autenticação do Xbox.'}
def canclose(p):
    return sid is not None and p['sid']==sid and p['name'].lower() in apps and p['window'] and p.get('born') and p['id']!=os.getpid()
def request_window(p):
    if not canclose(p) or not str(p['born']).isdigit():return False
    return action(f"$p=Get-Process -Id {int(p['id'])};if($p.SessionId -ne {sid} -or $p.ProcessName -ne {quote(p['name'])} -or $p.StartTime.ToFileTimeUtc().ToString() -ne '{p['born']}' -or !$p.CloseMainWindow()){{throw 'changed'}}")

Q=queue.Queue();halt=threading.Event();refresh=threading.Event()
def collector():
    due=nextproc=0;cached=None;procstamp=0
    while not halt.is_set():
        refresh.clear();start=time.monotonic()
        n=attempt(ps,net);stamp=time.monotonic()
        Q.put(('net',n,stamp))
        if start>=nextproc or current_page in ('proc','tips','users','diagnostic'):
            cached=attempt(processes);nextproc=start+max(12,cfg['interval']);procstamp=time.monotonic()
        Q.put(('system',attempt(vitals),cached,procstamp))
        a=attempt(neighbors,n['ip']) if n and n.get('ip') else None
        Q.put(('arp',a))
        if start>=due or current_page in ('ports','tcp','home'):Q.put(('tcp',*(attempt(sockets) or (None,None))))
        if start>=due:
            Q.put(('users',attempt(sessions)))
            Q.put(('sec',attempt(ps,security)))
            Q.put(('svc',attempt(services)))
            Q.put(('smb',attempt(shares)))
            due=start+30
        if refresh.wait(max(.3,cfg['interval']-time.monotonic()+start)):due=nextproc=0
bg='#090f19';side='#101925';card='#162231';line='#2a3c51';fg='#f3f8fd';mut='#afc0d3';teal='#48e1bf';sky='#88bcff';amber='#ffd18a'
light=cfg['theme']=='Claro'
if light:bg,side,card,line,fg,mut,teal,sky,amber='#eff4f9','#f9fbfd','#ffffff','#dbe5ef','#112638','#486079','#006e5c','#1754a1','#9a5006'
root=tk.Tk();root.title('Vigia  •  Monitor do sistema');root.configure(bg=bg)
root.geometry(f'{min(1310,root.winfo_screenwidth()-50)}x{min(850,root.winfo_screenheight()-85)}')
root.minsize(940,655)
def box(parent,color=bg):return tk.Frame(parent,bg=color)
def label(parent,text='',size=10,color=fg,bold=False):
    return tk.Label(parent,text=text,bg=parent['bg'],fg=color,font=('Segoe UI Semibold' if bold else 'Segoe UI',size),anchor='w',justify='left')
def button(parent,text,fn,primary=False):
    b=tk.Button(parent,text=text,command=fn,bg=teal if primary else line,fg=bg if primary else fg,font=('Segoe UI Semibold',10),bd=0,padx=13,pady=7,activebackground=sky,activeforeground=bg,cursor='hand2')
    def hover(e):
        if str(b['state'])=='disabled':return
        b.old_color=b['bg']
        if b.old_color=='#b4233a':b.config(bg='#96142d');return
        b.config(bg=('#08674f' if light else '#81f2d4') if primary else ('#c4dafa' if light else '#354e72'))
    def leave(e):
        if hasattr(b,'old_color'):b.config(bg=b.old_color)
    b.config(relief='flat',disabledforeground='#667d92' if light else '#96aabd')
    b.bind('<Enter>',hover);b.bind('<Leave>',leave)
    b.bind('<FocusIn>',lambda e:b.config(highlightbackground=sky,highlightcolor=sky))
    return b
sidebar=box(root,side);sidebar.pack(side='left',fill='y')
scroller=tk.Canvas(sidebar,bg=side,highlightthickness=0,width=202)
sidebar_scroll=ttk.Scrollbar(sidebar,command=scroller.yview);sidebar_scroll.pack(side='right',fill='y')
scroller.config(yscrollcommand=sidebar_scroll.set);scroller.pack(fill='y',expand=True)
rail=box(scroller,side);scroller.create_window(0,0,window=rail,anchor='nw',width=202)
rail.bind('<Configure>',lambda e:scroller.configure(scrollregion=scroller.bbox('all')))
from PIL import Image,ImageTk
brand=box(sidebar,side);brand.pack(before=scroller,fill='x',padx=14,pady=(18,12))
brandicon=ImageTk.PhotoImage(Image.open(Path(__file__).resolve().parent/'Vigia.ico').resize((37,37),Image.Resampling.LANCZOS))
tk.Label(brand,image=brandicon,bg=side).pack(side='left')
label(brand,'Vigia',20,fg,True).pack(side='left',padx=6)

body=box(root);body.pack(fill='both',expand=True,padx=22,pady=15)
head=box(body);head.pack(fill='x')
backbtn=button(head,'←',lambda:backwards());backbtn.config(bg=bg,fg=sky,padx=5,pady=0,font=('Segoe UI',15))
backbtn.pack(side='left',padx=(0,6))
title_icon=tk.Label(head,bg=bg,bd=0);title_icon.pack(side='left',padx=(0,9))
title=label(head,'',19,fg,True);title.pack(side='left')
refresh_btn=button(head,'↻  Atualizar',lambda:reload_current());refresh_btn.config(bg=card,fg=sky);refresh_btn.pack(side='right')
clock=label(head,'',9,mut)
head.bind('<Configure>',lambda e:clock.pack(side='right',padx=10) if e.width>860 else clock.pack_forget())
subtitle=label(body,'',10,mut);subtitle.pack(fill='x',pady=(2,9))
tk.Frame(body,bg=line,height=1).pack(fill='x',pady=(0,10))
body.bind('<Configure>',lambda e:subtitle.config(wraplength=max(300,e.width-10)))
notice=label(body,'',10,amber);notice.pack(side='bottom',fill='x',pady=(8,0))
pages={};buttons={}
def show(k,remember=True):
    global current_page,fold
    if remember and current_page and current_page!=k:past.append(current_page);del past[:-40]
    current_page=k
    backbtn.config(state='normal' if past else 'disabled',disabledforeground=line)
    fold=section_for[k] if section_for[k] in groups_ui else None
    nav_layout(k)
    if k in loaders:root.after_idle(lambda:load_page(k) if current_page==k else None)
    if k=="updates":root.after_idle(start_store)
    for x,f in pages.items():
        f.pack_forget();buttons[x].config(bg=greenbg if x==k else side,fg=teal if x==k else fg)
    notice.pack_forget()
    if k in views:root.after_idle(lambda:build_view(k) if current_page==k else None)
    if k=='settings':boards['settings'][0].yview_moveto(0)
    subtitle.config(text=home_caption() if k=='home' else guide[k],wraplength=max(615,body.winfo_width()-20))
    pages[k].pack(fill='both',expand=True);title.config(text=meta[k][0]);title_icon.config(image=navimages[k])
    if cfg['compactnav']:compact_rail(True)
    if k=='home':dashboard.yview_moveto(0);root.after_idle(draw)
    if k in tables and k in data:render(k)
    global slide_timer,ring_fraction
    if slide_timer is not None:root.after_cancel(slide_timer);slide_timer=None
    ring_fraction=1
    if cfg['motion']:slide_line(k,0)
    else:underline.place_forget()
oldnav=[('home','Visão geral',0xe80f),('tips','Sugestões',0xea80),('proc','Processos',0xe9d9),('users','Usuários',0xe77b),('svc','Serviços',0xe713),('updates','Atualizações',0xe895),('arp','Dispositivos',0xe772),('tcp','Conexões',0xe774),('ports','Portas locais',0xe968),('smb','Compartilhamento',0xe72d),('events','Histórico',0xe81c)]
groups=[('PAINEL','home diagnostic tips alerts'),('COMPUTADOR','perf proc users svc startup health'),('APLICATIVOS','installed explore updates'),('SEGURANÇA','security firewall threats signatures'),('REDE','arp tcp ports smb traffic stability'),('MANUTENÇÃO','clean storage events reports'),('SISTEMA','settings about')]
meta={k:(n,c) for k,n,c in oldnav}
meta.update(diagnostic=('Diagnóstico',0xe9f9),alerts=('Notificações',0xe7ed),perf=('Desempenho',0xe9d9),startup=('Inicialização',0xe7e8),health=('Meu computador',0xe95e),installed=('Instalados',0xe8b7),explore=('Explorar',0xe721),security=('Central de segurança',0xea18),firewall=('Firewall',0xe72e),threats=('Ameaças',0xe7ba),signatures=('Assinaturas',0xe73e),traffic=('Consumo',0xe9d9),stability=('Estabilidade',0xe701),clean=('Limpeza',0xe74d),storage=('Armazenamento',0xeda2),reports=('Relatórios',0xe9f9),settings=('Configurações',0xe713),about=('Sobre',0xe946))
nav=[(k,*meta[k]) for _,keys in groups for k in keys.split()]
from PIL import Image,ImageTk,ImageDraw,ImageFont
navimages={}
def icon(code,color=teal):
    im=Image.new('RGBA',(60,60))
    font=ImageFont.truetype(str(system.parent/'Fonts'/'segmdl2.ttf'),45)
    ImageDraw.Draw(im).text((30,30),chr(code),fill=color,font=font,anchor='mm')
    return ImageTk.PhotoImage(im.resize((20,20),Image.Resampling.LANCZOS))
guide={'diagnostic':'Verifique o computador sem alterar arquivos ou configurações.',
'home':'Acompanhe o uso do computador, a conexão e a proteção do Windows.',
'tips':'Confira o impacto de cada sugestão antes de fechar um aplicativo ou parar um serviço.',
'alerts':'Veja os avisos de segurança, rede e uso do computador.',
'perf':'Compare o uso de processador, memória e disco ao longo do tempo.',
'proc':'Descubra quais programas usam mais memória e processamento.',
'users':'Veja quem entrou neste computador e quais sessões continuam abertas.',
'svc':'Serviços trabalham em segundo plano. Parar um deles pode afetar outros programas.',
'startup':'Escolha o que inicia com o Windows. As entradas pausadas podem ser restauradas.',
'health':'Consulte os componentes, a capacidade e os sensores do computador.',
'installed':'Encontre programas instalados, marque favoritos ou desinstale um aplicativo.',
'explore':'Pesquise no catálogo do Windows para encontrar e instalar novos aplicativos.',
'updates':'Confira as versões disponíveis e escolha o que atualizar.',
'security':'Confira as proteções ativas e os pontos que precisam de atenção.',
'firewall':'Veja como o Windows protege cada tipo de rede.',
'threats':'Consulte as detecções do Microsoft Defender e o resultado de cada ação.',
'signatures':'Confira a identidade digital dos arquivos e quem os publicou.',
'arp':'Aparelhos vistos recentemente por este computador podem já estar desconectados.',
'tcp':'Veja com quais endereços os programas deste computador se comunicam.',
'ports':'Veja quais programas aguardam conexões. Uma porta local pode não estar acessível pela internet.',
'smb':'Confira quem acessa arquivos compartilhados neste computador.',
'traffic':'Compare os dados recebidos e enviados por cada aplicativo.',
'stability':'Verifique o tempo de resposta e as interrupções da conexão.',
'clean':'Analise os arquivos, revise a seleção e exclua apenas o que não precisa mais.',
'storage':'Veja quanto espaço está ocupado e quanto ainda está livre.',
'events':'Consulte o registro de atividades do Vigia.',
'reports':'Compare períodos e exporte os resultados em PDF ou CSV.',
'settings':'Personalize a experiência e escolha como o Vigia deve funcionar.',
'about':'Informações do programa e localização dos dados.'}
search_terms={'diagnostic':'analisar integridade diagnostico verificar computador saúde problemas correções sfc','proc':'lento travando cpu ram tarefas fechar','health':'gpu hardware pc especificações bateria temperatura notebook placa vídeo processador bios','tips':'otimizar acelerar economizar','startup':'boot ligar login arranque','security':'antivírus virus antivirus defender pontuação','threats':'malware vírus quarentena','clean':'lixeira apagar excluir duplicados liberar espaço cache','alerts':'limites alertas','events':'logs histórico','traffic':'internet consumo dados','stability':'ping latência perda','arp':'wifi wi-fi roteador dispositivos aparelhos ip','tcp':'ip conexão remota','settings':'preferências idioma tema escuro claro backup agendar horário limites','updates':'winget upgrade','smb':'smb','ports':'udp tcp','users':'contas login'}
past=[];fold=None;groupicons={};groups_ui={};section_for={k:name for name,keys in groups for k in keys.split()};finder=None
def nav_toggle(section):
    if cfg['compactnav']:return
    global fold
    fold=None if fold==section else section
    nav_layout(current_page)
    if fold:
        def show_section():
            content=groups_ui[section][1]
            if content.winfo_ismapped() and content.winfo_rooty()+content.winfo_height()>scroller.winfo_rooty()+scroller.winfo_height():
                scroller.yview_moveto(max(0,content.winfo_rooty()-rail.winfo_rooty()-48)/max(1,rail.winfo_height()))
        root.after_idle(lambda:root.after_idle(show_section))
def nav_layout(k):
    if cfg['compactnav']:return
    for name,(toggle,content) in groups_ui.items():
        opened=name==fold
        toggle.config(text='   '+name.capitalize()+('    ▾' if opened else '    ›'),fg=sky if opened or section_for[k]==name else fg,bg=side)
        if opened:content.pack(fill='x')
        else:content.pack_forget()
    def reveal():
        if not buttons[k].winfo_ismapped():return
        y=buttons[k].winfo_rooty()-rail.winfo_rooty()
        if y<scroller.canvasy(0) or y+36>scroller.canvasy(scroller.winfo_height()):
            scroller.yview_moveto(max(0,y-125)/max(rail.winfo_height(),1))
    if section_for[k]==fold:root.after_idle(reveal)
    elif k in ('home','tips','alerts') and not fold:scroller.yview_moveto(0)
def home_caption():
    if cfg['mode']=='Essencial':return 'Seu computador em tempo real' + ('    •    '+current['name'] if current else '')
    if not current:return platform.node()+'    •    Rede indisponível' if clock['text'] else 'Consultando o computador…'
    return f"{platform.node()}     •     {current['name']}     •     {current['ip'] or 'IPv6'}     •     Gateway  {current['gw'].split()[-1] if current['gw'] else '—'}"
def backwards(e=None):
    if past:show(past.pop(),False)
def finder_open(e=None):
    global finder
    if finder and finder.winfo_exists():finder.lift();return
    win=finder=tk.Toplevel(root,bg=bg);win.transient(root);win.title('Buscar no Vigia')
    win.geometry(f'620x475+{max(0,root.winfo_rootx()+(root.winfo_width()-620)//2)}+{max(0,root.winfo_rooty()+50)}')
    win.minsize(510,385)
    label(win,'O que você quer fazer?',15,fg,True).pack(fill='x',padx=20,pady=(17,10))
    field=box(win,card);field.pack(fill='x',padx=20)
    tk.Label(field,image=symbol(0xe721,sky),bg=card).pack(side='left',padx=12)
    query=win.query=tk.StringVar()
    entry=tk.Entry(field,textvariable=query,relief='flat',bg=card,fg=fg,insertbackground=teal,font=('Segoe UI',12))
    entry.pack(fill='x',expand=True,ipady=10,padx=6)
    footer=label(win,'',10,mut);footer.pack(side='bottom',fill='x',padx=20,pady=10)
    results=tk.Listbox(win,bg=side,fg=fg,selectbackground=accent,selectforeground=teal,activestyle='none',bd=0,highlightthickness=0,exportselection=False,font=('Segoe UI',12))
    results.pack(fill='both',expand=True,padx=20,pady=(10,0))
    hits=[]
    def focus_result(n):
        if not hits:return
        i=max(0,min(n,len(hits)-1));results.selection_clear(0,'end');results.selection_set(i);results.see(i);footer.config(text=guide[hits[i]],wraplength=max(440,win.winfo_width()-55))
    def match(*_):
        hits.clear();results.delete(0,'end')
        words_=[normalized(t) for t in query.get().split() if normalized(t) not in ('o','a','os','as','de','da','do','em','meu','minha','como','para')]
        for k,name,g in sorted(nav,key=lambda r:not normalized(r[1]).startswith(normalized(query.get()))):
            hay=normalized(name+guide[k]+search_terms.get(k,'')+section_for[k])
            if all(part in hay for part in words_):
                hits.append(k);results.insert('end','    '+name+'     ·     '+section_for[k].capitalize())
        if hits:focus_result(0)
        else:footer.config(text='Nenhum resultado. Tente “memória”, “Wi-Fi” ou “atualizar”.')
    def choose(evt=None):
        if hits and results.curselection():
            k=hits[results.curselection()[0]];win.destroy();show(k)
    query.trace_add('write',match);match()
    entry.bind('<Down>',lambda e:focus_result((results.curselection() or (0,))[0]+1))
    entry.bind('<Up>',lambda e:focus_result((results.curselection() or (0,))[0]-1))
    results.bind('<ButtonRelease-1>',choose)
    win.bind('<Escape>',lambda e:win.destroy());win.bind('<Return>',choose);win.grab_set();entry.focus_set()
def nav_entry(parent,k):
    name,glyph=meta[k];navimages[k]=icon(glyph,sky)
    b=button(parent,name,lambda:show(k))
    b.config(anchor='w',padx=9,pady=6,font=('Segoe UI Semibold',10),image=navimages[k],compound='left',text='   '+name,activebackground=line,activeforeground=fg)
    b.pack(fill='x',padx=(10 if section_for[k] not in ('PAINEL','SISTEMA') else 7,7),pady=1)
    b.bind('<Enter>',lambda e:b.config(bg=line))
    b.bind('<Leave>',lambda e:b.config(bg=greenbg if current_page==k else side))
    buttons[k]=b;pages[k]=box(body)
def attach_wheel(parent):
    parent.bind('<MouseWheel>',lambda e:scroller.yview_scroll(-int(e.delta/120)*3,'units'))
    for ch in parent.winfo_children():attach_wheel(ch)
searchpic=icon(0xe721,sky)
searchnav=button(sidebar,'  Buscar          Ctrl+K',finder_open);searchnav.config(image=searchpic,compound='left',font=('Segoe UI',10),fg=mut,anchor='w',bg=line)
searchnav.pack(before=scroller,fill='x',padx=12,pady=(0,12))
fixed=box(sidebar,side);fixed.pack(side='bottom',before=scroller,fill='x',pady=(5,7))
tk.Frame(fixed,height=1,bg=line).pack(fill='x',padx=14,pady=(0,5))
for section,keys in groups:
    if section in ('PAINEL','SISTEMA'):
        for k in keys.split():nav_entry(rail if section=='PAINEL' else fixed,k)
        if section=='PAINEL':tk.Frame(rail,height=1,bg=line).pack(fill='x',padx=15,pady=10)
        continue
    block=box(rail,side);block.pack(fill='x',pady=1)
    toggle=button(block,section,lambda sec=section:nav_toggle(sec))
    groupicons[section]=icon({'COMPUTADOR':0xe7f8,'SEGURANÇA':0xea18,'APLICATIVOS':0xe71d,'REDE':0xe701,'MANUTENÇÃO':0xe90f}[section],sky)
    toggle.configure(anchor='w',image=groupicons[section],compound='left',bg=side,font=('Segoe UI Semibold',10),padx=16,pady=8,activebackground=line,activeforeground=fg)
    toggle.pack(fill='x')
    content=box(block,side);groups_ui[section]=toggle,content
    for k in keys.split():nav_entry(content,k)
attach_wheel(scroller);attach_wheel(rail)
root.bind('<Control-k>',finder_open);root.bind('<Alt-Left>',backwards);root.bind('<F5>',lambda e:reload_current())

home=pages['home']
metrics=dict.fromkeys(('rx','tx','link','fw','av','smb','arp','tcp','proc','svc','users'),'—')
points=deque(maxlen=60)
resources=[(None,'Aguardando leitura')]*3
speed_result='Teste de velocidade'
tip_count=None
dashboard=tk.Canvas(home,bg=bg,bd=0,highlightthickness=0,width=100,height=100)
home_scroll=ttk.Scrollbar(home,command=dashboard.yview);home_scroll.pack(side='right',fill='y');dashboard.config(yscrollcommand=home_scroll.set);dashboard.pack(fill='both',expand=True,padx=(0,6))
targets=[]
def home_action(e):
    x,y=e.x,dashboard.canvasy(e.y)
    dashboard.delete('hoverCard')
    for a,b,c,d,fn in targets:
        if a<=x<=c and b<=y<=d:
            if e.type==tk.EventType.ButtonPress:fn()
            else:
                dashboard.config(cursor='hand2')
                dashboard.create_line(a+5,b+16,a+5,d-16,width=3,fill=teal,capstyle='round',tags='hoverCard') if b==0 else dashboard.create_line(a+14,d-2,c-14,d-2,width=2,fill=teal,tags='hoverCard')
            return
    dashboard.config(cursor='arrow')
dashboard.bind('<Leave>',lambda e:dashboard.delete('hoverCard'))
dashboard.bind('<Motion>',home_action)
dashboard.bind('<Button-1>',home_action)
dashboard.bind('<MouseWheel>',lambda e:dashboard.yview_scroll(-int(e.delta/120)*3,'units'))
def fmt(value,digits=1):
    return f'{value:.{digits}f}'.replace('.',',')
def volume(v):
    return fmt(v/1e9)+' GB' if v>=1e9 else fmt(v/1e6)+' MB'
def throughput(v):
    if v is None:return '—'
    if 0<v<1:return fmt(v*1000,1)+' Kbps'
    return fmt(v,2)+' Mbps'
from functools import lru_cache
@lru_cache(maxsize=20)
def face(size,bold):
    return tkfont.Font(family='Segoe UI Semibold' if bold else 'Segoe UI',size=-size)
def draw(*args):
    cv=dashboard
    if not cv.winfo_ismapped():return
    cv.delete('all');targets.clear()
    w=cv.winfo_width()-2;h=max(542,cv.winfo_height()-2);gap=14 if w>900 else 10
    h=min(695,max(542,h-130))
    def text(x,y,s,size=14,color=fg,bold=False,anchor='w',width=None):
        font=face(size,bold)
        if width:s=clip(font,str(s),int(width))
        cv.create_text(round(x),round(y),anchor=anchor,font=font,text=s,fill=color)
    def panel(x,y,W,H,fill=card,r=14):
        x2=x+W;y2=y+H;r=min(r,H/2,W/2)
        cv.create_polygon(x+r,y,x2-r,y,x2,y,x2,y+r,x2,y2-r,x2,y2,x2-r,y2,x+r,y2,x,y2,x,y2-r,x,y+r,x,y,smooth=True,splinesteps=16,fill=fill)
    def line_(x,y,end,col=line,thick=1):
        cv.create_line(x,y,end,y,width=thick,fill=col,capstyle='round')
    def glyph(x,y,code,c):
        cv.create_image(x,y,image=symbol(code,c))
    def target(x,y,W,H,page):
        targets.append((x,y,x+W,y+H,lambda:show(page)))
    compact=w<900;pad=14 if compact else 22
    top=min(152,max(106,round(h*.20)));bottom=min(126,max(85,round(h*.16)))
    col=(w-2*gap)/3
    for i,(title_,color,dest) in enumerate([('Processador',teal,'proc'),('Memória RAM',sky,'proc'),('Disco '+system.drive,purple,'users')]):
        x=i*(col+gap);panel(x,0,col,top)
        line_(x+pad,2,x+pad+42,color,3)
        target(x,0,col,top,'perf' if i!=2 else 'storage')
        percent,detail=resources[i]
        text(x+pad,top*.22,title_,14,color,True)
        text(x+pad,top*.51,'—' if percent is None else fmt(percent,0)+'%',30 if compact else 35,fg,True)
        text(x+pad,top*.81,detail,12 if compact else 14,mut,width=col-2*pad)
        radius=min((col-152)/2,top*.235,42)
        cx=x+col-pad-radius-3;cy=top*.415
        bounds=(cx-radius,cy-radius,cx+radius,cy+radius)
        cv.create_oval(*bounds,outline=line,width=5)
        if percent is not None and percent>0:
            cv.create_arc(*bounds,start=90,extent=-min(359.99,percent*3.6)*ring_fraction,style='arc',outline=color,width=5,tags='gauge'+str(i))
        glyph(cx,cy,[0xe9d9,0xe950,0xeda2][i],color)
    y=top+gap;mid=h-top-bottom-gap*2
    right=max(265,min(450,round(w*.33)));left=w-gap-right;rx=left+gap
    panel(0,y,left,mid);panel(rx,y,right,mid)
    text(pad,y+26,'Uso da rede agora',18,fg,True)
    target(0,y,left,mid-56,'traffic')
    scaleunit='Mbps' if max([0]+[max(p) for p in points])>=1 else 'Kbps'
    text(left-pad,y+26,'Escala em '+scaleunit,13,mut,True,'e')
    for i,(key,name,c) in enumerate([('rx','↓  Recebendo',teal),('tx','↑  Enviando',sky)]):
        x=pad+i*left/2
        text(x,y+54,name,14,c,True)
        text(x,y+84,metrics[key],20 if compact else 24,fg,True)
    peak=max([0.001]+[max(p) for p in points])
    plot_top=y+111;plot_end=y+mid-94;plot_right=left-pad
    for i in range(3):
        yy=plot_top+i*(plot_end-plot_top)/2
        line_(pad+52,yy,plot_right)
        text(pad,yy-1,fmt(peak*(1-i/2)*(1000 if peak<1 else 1),1),11,mut,width=48)
    if len(points)>1:
        for j,c in enumerate((teal,sky)):
            xy=[(pad+52+(plot_right-pad-52)*i/(len(points)-1),plot_end-(plot_end-plot_top)*p[j]/peak) for i,p in enumerate(points)]
            cv.create_line(*xy,fill=c,width=2.5,joinstyle='round')
            u,v=xy[-1];cv.create_oval(u-3,v-3,u+3,v+3,fill=c,outline=c)
    else:text(left/2,(plot_top+plot_end)/2,'Aguardando tráfego…' if current else 'Sem dados de rede',13,mut,False,'center')
    text(pad,y+mid-74,'Desde a abertura   ↓ '+volume(totals[0])+'    ↑ '+volume(totals[1]),13,mut,width=left-2*pad)

    line_(pad,y+mid-55,left-pad)
    text(pad,y+mid-28,speed_result,13,mut,width=left-2*pad-125)
    measuring=speed_result.startswith('Medindo')
    panel(left-pad-118,y+mid-44,118,33,line if measuring else teal,9)
    text(left-pad-59,y+mid-28,'Medindo…' if measuring else 'Testar internet',13,fg if measuring else bg,True,'center')
    if not measuring:targets.append((left-pad-118,y+mid-44,left-pad,y+mid-11,test_speed))
    text(rx+pad,y+26,'Proteção e acesso',18,fg,True)
    entries=[('fw','Firewall',0xea18,'firewall'),('av','Defender',0xe73e,'security'),('users','Sessões ativas',0xe77b,'users'),('smb','Arquivos (SMB)',0xe72d,'smb'),('link','Link local',0xe701,'arp')]
    step=(mid-99)/5
    for i,(key,name,g,page) in enumerate(entries):
        yy=y+46+i*step;center=yy+step/2
        line_(rx+pad,yy,w-pad)
        glyph(rx+pad+10,center,g,sky)
        text(rx+pad+30,center,'Arquivos' if compact and key=='smb' else name,13 if compact else 14,mut,width=right-2*pad-121)
        s=metrics[key];out={'Tempo real ativo':'Ativo','Tempo real inativo':'Inativo','Perfis ativos':'Ativo','Indisponível':'Sem leitura'}.get(s,s)
        color=amber if s in ('Revisar perfis','Tempo real inativo','Parcial') else teal if out=='Ativo' else mut if out=='Sem leitura' else fg
        text(w-pad,center,out,13 if compact else 14,color,True,'e',right-2*pad-120)
        target(rx,yy,right,step,page)
    panel(rx+pad,y+mid-44,right-2*pad,33,('#dceaff' if light else '#223d53'),9)
    text(rx+pad+13,y+mid-28,'Sugestões'+('  ·  '+str(tip_count) if tip_count is not None else ''),14,sky,True)
    text(w-pad-13,y+mid-28,'→',19,sky,True,'e')
    target(rx+pad,y+mid-44,right-2*pad,33,'tips')
    y=h-bottom;panel(0,y,w,bottom)
    for i,(key,name) in enumerate([(k,{'smb':'Arquivos em rede','arp':'Dispositivos','ports':'Portas'}.get(k,meta[k][0])) for k in cfg['cards']]):
        x=i*w/4
        if i:cv.create_line(x,y+16,x,h-16,fill=line)
        cv.create_image(x+pad+10,y+bottom*.33,image=navimages[key])
        text(x+pad+29,y+bottom*.33,name,13 if compact else 15,mut,True,width=w/4-2*pad-28)
        val=metrics.get(key,'—')
        text(x+pad,y+bottom*.68,'Sem leitura' if val=='Indisponível' else val,15 if val=='Indisponível' else 23,mut if val=='Indisponível' else fg,True)
        text(x+w/4-pad,y+bottom*.68,'›',20,sky,True,'e')
        target(x,y,w/4,bottom,key)
    intro=158 if compact else 166
    cv.move('all',0,intro)
    targets[:]=[(a,b+intro,c,d+intro,fn) for a,b,c,d,fn in targets]
    score,coverage=rating()
    todo=priorities()
    col=w*.54
    panel(0,0,col,intro-gap,accent)
    cx,cy=60,70
    cv.create_oval(cx-39,cy-39,cx+39,cy+39,outline=line,width=7)
    if score is not None:
        cv.create_arc(cx-39,cy-39,cx+39,cy+39,start=90,extent=-min(359.99,score*3.6)*ring_fraction,outline=teal if score>=80 else amber,width=7,style='arc',tags='healthArc')
    text(cx,cy-6,'—' if score is None else str(score),24,fg,True,'center')
    text(cx,cy+15,'de 100',11,mut,False,'center')
    text(116,24,greeting(),17 if compact else 21,fg,True,width=col-128)
    text(116,53,'Saúde do computador',14,sky,True,width=col-122)
    text(116,75,f'{coverage}% dos critérios avaliados' if coverage else 'Aguardando medições',13,mut,width=col-122)
    panel(116,95,min(col-130,200),34,teal,10)
    text(116+min(col-130,200)/2,112,'Analisar computador' if 'diagnosis' not in busy else 'Análise em andamento',13,bg,True,'center')
    targets.append((116,95,col-14,129,start_diagnosis))
    target(0,0,col,intro-gap,'diagnostic')
    x=col+gap;panel(x,0,w-x,intro-gap)
    text(x+pad,24,'Próximas ações',16,fg,True)
    line_(x+pad,38,w-pad,line)
    for i,(msg,key,c) in enumerate(todo[:3]):
        yy=54+32*i
        glyph(x+pad+7,yy,meta[key][1],c)
        text(x+pad+24,yy,msg,13 if compact else 14,fg,width=w-x-2*pad-40)
        text(w-pad,yy,'›',19,c,True,'e')
        target(x,yy-15,w-x,30,key)
    y=intro+h+gap
    panel(0,y,w,185)
    text(pad,y+25,'Últimas 24 horas',17,fg,True)
    text(w-pad,y+25,'CPU',13,teal,True,'e')
    text(w-pad-55,y+25,'Memória',13,sky,True,'e')
    for j in (0,50,100):
        yy=y+148-j
        text(pad,yy,str(j)+'%',11,mut);line_(pad+44,yy,w-pad)
    for j,c in enumerate((teal,sky)):
        last=None
        for t,a,b in hourly:
            v=(a,b)[j]
            if v is None:continue
            xx=pad+44+(w-pad*2-44)*max(0,min(1,(t*900+450-now()+86400)/86400));yy=y+148-v
            if last and last[2]+1==t:cv.create_line(last[0],last[1],xx,yy,fill=c,width=2)
            cv.create_oval(xx-2,yy-2,xx+2,yy+2,fill=c,outline='')
            last=(xx,yy,t)
    if not hourly:text(w/2,y+96,'O histórico será preenchido durante o uso.',13,mut,False,'center')
    for j in range(5):text(pad+44+(w-pad*2-44)*j/4,y+167,'Agora' if j==4 else time.strftime('%H:%M',time.localtime(now()-86400+j*21600)),11,mut,False,'e')
    target(0,y,w,185,'perf')
    cv.configure(scrollregion=(0,0,w,y+189),yscrollincrement=14)

dashboard.bind('<Configure>',draw);dashboard.bind('<Map>',draw)

from tkinter import font as tkfont
from functools import lru_cache
st=ttk.Style();st.theme_use('clam')
st.configure('TCombobox',padding=5,arrowcolor=sky,bordercolor=line,fieldbackground=card,background=line,foreground=fg,lightcolor=line,darkcolor=line)
st.map('TCombobox',fieldbackground=[('readonly',card)],foreground=[('disabled',mut),('readonly',fg)],selectbackground=[('readonly',card)],selectforeground=[('readonly',fg)],background=[('active',line)])
root.option_add('*TCombobox*Listbox.background',card);root.option_add('*TCombobox*Listbox.foreground',fg)
root.option_add('*TCombobox*Listbox.selectBackground',line);root.option_add('*TCombobox*Listbox.selectForeground',fg)
for axis in ('Vertical','Horizontal'):
    name=axis+'.TScrollbar'
    st.configure(name,background='#b4c7da' if light else '#364c60',troughcolor=side,bordercolor=side,arrowcolor=mut,lightcolor=side,darkcolor=side,arrowsize=12)
    st.map(name,background=[('active','#547498')])
tables={};data={};filters={};counts={};bars={};sorts={}
normal=tkfont.Font(family='Segoe UI',size=10)
strong=tkfont.Font(family='Segoe UI Semibold',size=10)
small=tkfont.Font(family='Segoe UI Semibold',size=9)
mono=tkfont.Font(family='Consolas',size=10)
purple='#7342bb' if light else '#c4afff';grey=mut
@lru_cache(maxsize=1024)
def symbol(code,color):
    return icon(code,color)
def category(k,r):
    name=str(r[0]).casefold()
    if k in ('proc','tcp','ports'):
        for pat,g,c in [('chrome|firefox|edge|opera|brave',0xe774,sky),('chatgpt|codex|openai',0xe8bd,teal),('whatsapp|slack|teams|discord|zoom',0xe8bd,'#75dfac'),('spotify|vlc|music',0xe8d6,'#92e89b'),('defend|msmpeng|security|antivirus',0xea18,teal),('explorer',0xe8b7,amber),('system|svchost|dwm|runtime|host|memory compression',0xe713,grey),('python|powershell|cmd|code',0xe756,purple)]:
            if re.search(pat,name):return g,c
        return 0xe737,sky
    if k not in ('proc','tcp','ports','arp','events','tips','svc','users','smb'):return meta[k][1],sky
    if k=='arp':return {'Celular':0xe8ea,'TV':0xe7f4,'Tablet':0xe70a,'Roteador':0xe701,'Impressora':0xe749,'Computador':0xe7f8}.get(r[0],0xe9ce),teal
    if k=='events':return (0xe7ba,amber) if re.search('alterado|inativo|indisponível|novo mac',str(r[1]),re.I) else (0xe946,sky)
    if k=='tips':return {'Aplicativo':(0xe737,sky),'Serviço':(0xe713,purple),'Sessão SMB':(0xe72d,teal)}[r[0]]
    if k=='svc':return (0xea18,teal) if r[2]=='Protegida' else (0xe713,purple)
    return (0xe77b,sky) if k=='users' else (0xe72d,teal)
translations={'ESTABLISHED':'Estabelecida','TIME_WAIT':'Em espera','CLOSE_WAIT':'Aguardando fim','SYN_SENT':'Conectando','FIN_WAIT_1':'Encerrando 1','FIN_WAIT_2':'Encerrando 2','CLOSED':'Fechada','LISTENING':'Escutando'}
def display(k,j,v):
    if k=='clean' and j==2:return pretty_size(int(v))
    if k=='tcp' and j==3:return translations.get(v,v)
    if k=='proc' and j==6 and v=='Sem sugestão':return '—'
    if k=='proc' and j in (2,3) and v!='—':return format(float(v),'.1f' if j==2 else '.2f').replace('.',',')
    return v
def pill(k,j,v):
    if k=='proc' and j==6:return amber if v=='Revisar uso' else None
    if k=='tcp' and j==3:return teal if v in ('ESTABLISHED','ESTABELECIDA') else amber if 'WAIT' in v else sky
    if k=='users' and j==2:return grey if v=='Desconectada' else teal
    if k=='svc' and j==2:return sky if v=='Protegida' else purple
    if k=='ports' and j==1:return sky if v=='TCP' else purple
    if k=='arp' and j==4:return teal if v=='Este PC' else sky
    if k=='smb' and j==2:return amber if v!='0' else grey
def clip(font,s,w):
    if font.measure(s)<=w:return s
    a,b=0,len(s)
    while a<b:
        m=(a+b+1)//2
        if font.measure(s[:m]+'…')<=w:a=m
        else:b=m-1
    return s[:a]+'…'
essential={'proc':[0,7,2,3,6],'tcp':[0,4,2,3],'svc':[0,3,2],'users':[0,2,3,6,7],'arp':[0,1,2,4],'ports':[0,4,1,2],'tips':[0,1,2,3],'startup':[0,1,3,4,5],'installed':[0,1,2,4],'explore':[0,1,2,4],'clean':[0,1,2,3,4],'smb':[0,1,2]}
glossary={'proc':'PID é o identificador do processo. CPU indica o uso do processador. RAM mede a memória em uso.','tcp':'Local é o endereço do seu computador. Remoto é o outro lado da conexão. O número após os dois-pontos identifica a porta.','arp':'IP é o endereço na rede. MAC identifica a interface de rede e pode mudar por privacidade.','ports':'TCP e UDP são formas de comunicação entre programas. PID identifica o processo responsável.','smb':'SMB é o protocolo de compartilhamento de arquivos do Windows.','startup':'Run é uma lista de programas que o Windows abre quando você entra na conta.','clean':'Marque as categorias e clique em Analisar agora. Marque os arquivos na primeira coluna ou use a barra de espaço.'}
entries={};column_switch={}
class Grid(tk.Canvas):
    def __init__(self,frame,k,cols):
        super().__init__(frame,bg=side,highlightthickness=0,bd=0,takefocus=True,width=100,height=100)
        self.k=k;self.cols=cols;self.index=list(range(len(cols)));
        if k in orgpages:self.index.insert(1,self.index.pop())
        self.all_index=self.index[:];self.simple=k in essential and cfg['mode']=='Essencial'
        if self.simple:self.index=essential[k]
        self.rows=[];self.sel=self.hover=None;self.top=self.left=0;self.rh=max(43,normal.metrics('linespace')+18)
        self.header=40;self.widths=[];self.empty='Coletando dados…';self.maxram=1
        self.v=ttk.Scrollbar(frame,command=lambda *a:self.move(True,*a))
        self.h=ttk.Scrollbar(frame,orient='horizontal',command=lambda *a:self.move(False,*a))
        frame.rowconfigure(0,weight=1);frame.columnconfigure(0,weight=1)
        self.grid(row=0,column=0,sticky='nsew');self.v.grid(row=0,column=1,sticky='ns');self.h.grid(row=1,column=0,sticky='ew')
        self.bind('<Configure>',lambda e:self.paint());self.bind('<Map>',lambda e:self.paint())
        self.bind('<MouseWheel>',lambda e:self.move(True,'scroll',-int(e.delta/120)*3,'units'))
        self.bind('<Shift-MouseWheel>',lambda e:self.move(False,'scroll',-int(e.delta/120)*2,'units'))
        self.bind('<Motion>',self.motion);self.bind('<Leave>',lambda e:self.highlight(None))
        self.bind('<Button-1>',self.click);self.bind('<Double-1>',self.details)
        self.bind('<Return>',lambda e:self.details());self.bind('<Control-c>',lambda e:self.copy())
        for key,n in [('Up',-1),('Down',1),('Prior',-10),('Next',10)]:
            self.bind('<'+key+'>',lambda e,n=n:self.navigate(n))
    def toggle(self,b):
        self.simple=not self.simple
        self.index=essential[self.k] if self.simple else self.all_index
        self.left=0
        b.config(text='Mostrar mais colunas' if self.simple else 'Mostrar menos colunas')
        self.paint()
    def copy(self):
        if self.sel is not None:
            root.clipboard_clear();root.clipboard_append('\t'.join(map(str,self.rows[self.sel])))
    def details(self,e=None):
        if e and e.y<self.header:return
        if self.sel is None:return messagebox.showinfo('Detalhes','Selecione uma linha para ver os detalhes.')
        row=self.rows[self.sel]
        w=tk.Toplevel(root,bg=bg);w.title('Vigia  •  Detalhes');w.transient(root)
        label(w,buttons[self.k]['text'].strip(),15,teal,True).pack(anchor='w',padx=20,pady=12)
        text=tk.Text(w,width=65,height=min(23,len(row)*3+3),bg=card,fg=fg,font=('Segoe UI',11),relief='flat',padx=15,pady=12,wrap='word',selectbackground=line)
        scroll=ttk.Scrollbar(w,command=text.yview);scroll.pack(side='right',fill='y');text.configure(yscrollcommand=scroll.set)
        text.pack(fill='both',expand=True,padx=18);text.tag_configure('key',foreground=sky,font=('Segoe UI',9,'bold'))
        for (name,_),v in zip(self.cols,row):
            text.insert('end',name.upper()+'\n','key');text.insert('end',str(v)+'\n\n')
        text.config(state='disabled')
        actions=box(w);actions.pack(fill='x',padx=18,pady=12)
        button(actions,'Copiar dados',lambda:copy_text('\n'.join(str(col[0])+': '+str(val) for col,val in zip(self.cols,row)))).pack(side='left')
        button(actions,'Fechar',w.destroy,True).pack(side='right');w.bind('<Escape>',lambda e:w.destroy())
    def navigate(self,n):
        if self.rows:self.see(max(0,min(len(self.rows)-1,self.sel+n if self.sel is not None else 0)))
    def see(self,i):
        self.sel=i;self.top=max(0,min(i,max(self.top,i-self.limit+1)));self.paint()
    def highlight(self,i):
        if self.hover!=i:self.hover=i;self.paint()
    def motion(self,e):
        self.config(cursor='hand2' if e.y<self.header else 'arrow')
        self.highlight(None if e.y<self.header else self.top+(e.y-self.header)//self.rh)
    def click(self,e):
        self.focus_set()
        if e.y<self.header:
            x=-self.left
            for j in self.index:
                width=self.widths[j]
                x+=width
                if e.x<x:order(self.k,j);return
        i=self.top+(e.y-self.header)//self.rh
        self.sel=i if 0<=i<len(self.rows) else None;self.paint()
    @property
    def limit(self):return max(1,(self.winfo_height()-self.header)//self.rh)
    def move(self,vertical,op,val,unit=None):
        total=len(self.rows) if vertical else sum(self.widths)
        now=self.top if vertical else self.left
        step=(self.limit if vertical else self.winfo_width()) if unit=='pages' else (1 if vertical else 45)
        dest=round(float(val)*total) if op=='moveto' else now+int(val)*step
        if vertical:self.top=dest
        else:self.left=dest
        self.paint()
    def paint(self):
        if not self.winfo_ismapped():return
        self.delete('all');w=self.winfo_width();h=self.winfo_height();k=self.k
        base={'proc':[238,78,148,120,85,86,143],'tcp':[218,338,338,162],'events':[210,490],'users':[160,120,143,100,60,110,105,105],'tips':[164,160,165,385],'arp':[165,155,135,175,136]}.get(k,[size for _,size in self.cols])
        if len(base)<len(self.cols):base.append(184)
        base=[max(b,small.measure(name)+44) for b,(name,_) in zip(base,self.cols)]
        if self.simple:
            base=[max(small.measure(self.cols[i][0])+45, min(b,180 if i==0 else 148)) if i in self.index else 0 for i,b in enumerate(base)]
            if k=='tips':base[3]=245
            if k=='tcp':base[2]=235
        extra=max(0,w-sum(base));self.widths=[b+extra*b//sum(base) for b in base];self.widths[self.index[-1]]+=max(0,w-sum(self.widths))
        total=sum(self.widths);n=len(self.rows)
        self.left=max(0,min(self.left,total-w));self.top=max(0,min(self.top,n-self.limit))
        for sb,pos,count,span in [(self.v,self.top,n,self.limit),(self.h,self.left,total,w)]:
            if count>span:
                if not sb.winfo_manager():sb.grid()
                sb.set(pos/count,min(1,(pos+span)/count))
            elif sb.winfo_manager():sb.grid_remove()
        def rect(x,y,x2,y2,c):self.create_rectangle(x,y,x2,y2,fill=c,outline='')
        def txt(x,y,s,font,c,a='w'):self.create_text(x,y,text=s,fill=c,font=font,anchor=a)
        rect(0,0,w,self.header,('#e3edf6' if light else '#203449'));x=-self.left
        ordercol,desc=sorts.get(k,(-1,False))
        for j in self.index:
            name=self.cols[j][0];width=self.widths[j]
            active=j==ordercol
            txt(x+(52 if not j and k!='clean' else 12),20,name+('   ↓' if desc else '   ↑' ) if active else name,small,teal if active else ('#29446b' if light else '#bfd0ea'))
            if active:rect(x+10,38,x+width-10,40,teal)
            x+=width
        if not n:
            self.create_image(w//2,h//2-6,image=navimages[k]);txt(w//2,h//2+24,self.empty,normal,mut,'center')
        for i in range(self.top,min(n,self.top+self.limit+1)):
            row=self.rows[i];y=self.header+(i-self.top)*self.rh;cy=y+self.rh//2
            color=('#c5e2ff' if light else '#144751') if i==self.sel else ('#e1ebfb' if light else '#20394b') if i==self.hover else ('#f6f9fc' if light else '#142131') if i%2 else ('#ffffff' if light else '#162434')
            rect(0,y,w,y+self.rh,color);rect(0,y+self.rh-1,w,y+self.rh,('#e6edf6' if light else '#243448'))
            if i==self.sel:rect(0,y,3,y+self.rh,teal)
            x=-self.left;code,tint=category(k,row)
            if k!="clean":self.create_image(x+26,cy,image=(appart.get(row[0]) if k=='installed' else appart.get(str(row[0]).lower().removesuffix('.exe')) if k in ('proc','tcp','ports') else None) or symbol(code,tint))
            for j in self.index:
                val=row[j];width=self.widths[j]
                raw=str(val);s=display(k,j,raw);a=x+(52 if j==0 else 12);end=x+width-13;x+=width
                if end<0 or a>w:continue
                if k=='clean' and j==0:
                    cx=x-width//2;on=row[-1] in marks
                    self.create_rectangle(cx-8,cy-8,cx+8,cy+8,outline=teal if on else mut,fill=teal if on else color,width=2)
                    if on:self.create_line(cx-5,cy,cx-1,cy+4,cx+6,cy-5,fill='white' if light else '#092532',width=2)
                    continue
                c=pill(k,j,raw)
                if self.cols[j][0]=='Organização':
                    shade=grey if s in ('Não identificada','—') else sky
                    if shade==sky:
                        self.create_image(a+9,cy,image=symbol(0xe821,sky));a+=25
                    txt(a,cy,clip(normal,s,end-a),normal,shade)
                elif c:
                    s=clip(small,s,end-a-29);b=a+small.measure(s)+29
                    self.create_line(a+11,cy,b-11,cy,width=23,capstyle='round',fill={teal:('#d2f4ea' if light else '#143c40'),amber:('#fff1d2' if light else '#42352a'),sky:('#dceafd' if light else '#213a58'),purple:('#e9dffd' if light else '#342e51'),grey:('#e1eaf4' if light else '#243249')}[c])
                    self.create_oval(a+8,cy-3,a+14,cy+3,fill=c,outline='');txt(a+19,cy,s,small,c)
                elif k=='proc' and j in (2,3) and raw!='—':
                    fraction=min(1,float(raw)/(self.maxram if j==2 else 100))
                    rect(a,cy+10,end,cy+13,'#30425d');rect(a,cy+10,a+(end-a)*fraction,cy+13,sky if j==2 else teal)
                    txt(end,cy-4,s,mono,fg,'e')
                else:
                    f=strong if (j==0 or k=="clean" and j==1) else mono if (k=='tcp' and j in (1,2)) or (k=='ports' and j==2) or (k=='arp' and j in (2,3)) else normal
                    txt(a,cy,clip(f,s,end-a),f,fg if not j else ('#25405e' if light else '#c4d3e9') if raw!='—' else '#768ba9')
def table(k,cols,hint):
    if k in orgpages:
        cols=cols+[('Organização',184)]
        hint+='   •   * Estimada pelo nome. Demais empresas vêm dos metadados do arquivo, sem validação de assinatura.'
    page=pages[k];bar=box(page);bar.pack(fill='x',pady=(0,9));bars[k]=bar
    search=box(bar,card);search.config(highlightthickness=1,highlightbackground=line);search.pack(side='left',padx=(0,6))
    tk.Label(search,image=symbol(0xe721,sky),bg=card).pack(side='left',padx=8)
    var=tk.StringVar();filters[k]=var
    entry=tk.Entry(search,textvariable=var,bg=card,fg=fg,insertbackground=teal,relief='flat',width=16,font=('Segoe UI',11))
    entries[k]=entry;entry.pack(side='left',ipady=7)
    tk.Button(search,text='×',command=lambda:var.set(''),font=('Segoe UI',13),bg=card,fg=mut,relief='flat',bd=0,padx=8,cursor='hand2').pack(side='left')
    hintlabel=label(search,'Filtrar resultados',10,mut)
    def placeholder(*_):
        if var.get() or entry.focus_get()==entry:hintlabel.place_forget()
        else:hintlabel.place(x=39,rely=.5,anchor='w')
    hintlabel.bind('<Button-1>',lambda e:entry.focus_set())
    entry.bind('<FocusIn>',lambda e:(search.config(highlightbackground=sky),placeholder()));entry.bind('<FocusOut>',lambda e:(search.config(highlightbackground=line),placeholder()))
    entry.bind('<Escape>',lambda e:var.set(''))
    var.trace_add('write',lambda *_:render(k,True));var.trace_add('write',placeholder);placeholder()
    toolbar=box(page);toolbar.pack(fill='x',pady=(0,8))
    def link(title_,fn):
        q=button(toolbar,title_,fn);q.configure(bg=bg,fg=sky,padx=7,pady=3,font=('Segoe UI Semibold',9))
        q.pack(side='right');return q
    link('Ajuda',lambda:messagebox.showinfo(meta[k][0],guide[k]+'\n\n'+glossary.get(k,'')+'\n'+hint))
    link('Ver detalhes',lambda:tables[k].details())
    if k in essential:more=column_switch[k]=link('Mostrar mais colunas' if cfg['mode']=='Essencial' else 'Mostrar menos colunas',lambda:tables[k].toggle(more))
    counts[k]=label(toolbar,'Consultando…',9,mut);counts[k].pack(side='left',fill='x',expand=True)
    page.bind('<Configure>',lambda e:counts[k].config(wraplength=max(230,e.width-350)))
    frame=box(page);frame.config(highlightthickness=1,highlightbackground=line);frame.pack(fill='both',expand=True)
    tables[k]=Grid(frame,k,cols)
def focus_filter(e=None):
    if current_page in entries:
        target=entries[current_page];target.focus_set();target.selection_range(0,'end')
    else:finder_open()
    return 'break'
root.bind('<Control-f>',focus_filter)
def order(k,i):
    prev,rev=sorts.get(k,(-1,False));sorts[k]=(i,not rev if prev==i else False);render(k,True)
def selected(k):
    t=tables[k]
    return tuple(map(str,t.rows[t.sel])) if t.sel is not None else ()
def render(k,reset=False):
    t=tables[k];old=selected(k);t.sel=None
    if reset:t.top=0
    rows=data.get(k);term=filters[k].get().strip().casefold()
    t.empty='Leitura indisponível nesta sessão' if rows is None else 'Nenhum resultado para a busca' if term else 'Nenhum registro no momento'
    if rows is not None and k in orgpages:rows=[tuple(r[:len(t.cols)-1])+(organization(k,r),) for r in rows]
    visible=[r for r in rows or [] if not term or advanced_filter(k,r,term)]
    if k in sorts:
        i,rev=sorts[k]
        def sortvalue(r):
            try:return (0,float(r[i]))
            except (TypeError,ValueError):return (1,str(r[i]).casefold())
        visible.sort(key=sortvalue,reverse=rev)
    counts[k].config(text=(f'{len(visible)} de {len(rows)} registros' if term else f'{len(visible)} registros') if rows is not None else 'Leitura indisponível',fg=mut if rows is not None else amber)
    t.rows=visible
    if k=='clean':
        if not term and not visible:t.empty='Selecione as categorias acima e clique em Analisar agora' if not clean_mode else 'Nenhum arquivo para revisar'
        clean_summary()
    if k=='proc':t.maxram=max([1]+[r[2] for r in rows or []])
    if old:
        for i,r in enumerate(visible):
            if (k=='clean' and r[-1]==old[-1]) or (k in ('proc','tips') and tuple(map(str,r[:2]))==old[:2]) or tuple(map(str,r))==old:t.sel=i;break
    t.paint()

def fill(k,rows):
    data[k]=rows
    if k in tables and k!=current_page and k not in ('svc','smb','tips','startup','clean','events') and root.winfo_ismapped():
        if k in metrics or k in ('ports','alerts'):metrics[k]='Indisponível' if rows is None else str(len(rows))
        return
    if k in globals().get('views',()):
        if current_page==k:build_view(k)
        return
    render(k)
    if k in metrics or k in ('ports','alerts'):metrics[k]='Indisponível' if rows is None else str(len(rows))
table('arp',[('Tipo',145),('Nome',175),('IPv4',120),('MAC',155),('Origem',125)],'O cache ARP pode conter aparelhos offline. Nomes vêm do DNS ou de apelidos locais. Tipos são estimativas. Para remover outro aparelho do Wi-Fi, use o painel do roteador.')
profile=box(pages['users'],card);profile.pack(fill='x',pady=(0,14))
avatar=tk.Canvas(profile,width=62,height=62,bg=card,highlightthickness=0);avatar.pack(side='left',padx=15,pady=15)
avatar.create_oval(2,2,60,60,fill=('#dceaff' if light else '#243e56'),outline=teal,width=2)
avatar.create_text(31,31,text=account[:2].upper(),fill=teal,font=('Segoe UI',16,'bold'))
elevated=bool(ct.windll.shell32.IsUserAnAdmin())
profiletext=label(profile,'',10,fg);profiletext.pack(side='left',padx=4,pady=9)
table('users',[('Conta',128),('Domínio',110),('Estado',104),('Sessão',100),('ID',65),('Cliente',100),('Processos',90),('RAM (MB)',92)],'O cartão identifica quem executa o Vigia. Os totais por sessão cobrem somente processos visíveis, inclusive os de outras contas na mesma sessão.')
table('proc',[('Processo',185),('PID',75),('RAM (MB)',100),('CPU (%)',85),('Sessão',75),('Janela',85),('Avaliação',155)],'RAM relativa ao maior processo visível na coleta. CPU de 0 a 100%.')
table('tips',[('Categoria',112),('Item',160),('Uso observado',160),('Antes de encerrar',395)],'Sugestões condicionais para itens visíveis. Confira se estão em uso. O consumo de RAM não indica ameaça. Fechar uma janela pode manter processos em segundo plano.')
table('svc',[('Serviço',290),('Nome interno',190),('Parada',125)],'Somente serviços em execução. A parada é normal, sem forçar dependências. Pode exigir privilégios de administrador.')
table('tcp',[('Processo',170),('Local',190),('Remoto',230),('Estado',135)],'Sessões TCP deste computador, exceto loopback. O endereço remoto pode ser da rede local.')
table('ports',[('Processo',200),('Protocolo',100),('Endereço local',220),('PID',90)],'Escutas TCP e pontos de conexão UDP. A lista não determina acessibilidade pela internet.')
table('smb',[('Cliente',220),('Conta',180),('Arquivos abertos',140),('ID da sessão',160)],'Encerra apenas o acesso a arquivos compartilhados neste PC. O cliente pode se reconectar. Sessões com arquivos abertos ficam protegidas.')
table('events',[('Data e hora',160),('Evento',550)],'Últimos 500 eventos registrados neste computador.')
events=deque(maxlen=500)
if log.exists():
    for raw in log.read_text(encoding='utf8',errors='replace').splitlines()[:500]:
        row=attempt(json.loads,raw)
        if isinstance(row,list) and len(row)==2:events.append(row)
def event(msg):
    if msg.startswith(('Serviço parado','Fechamento solicitado','Sessão SMB encerrada','Wi-Fi •')) and 'db' in globals():db.execute('INSERT INTO changes VALUES (?,?)',(now(),msg));db.commit()
    if 'alert' in globals() and any(t in msg for t in ('Novo MAC','MAC alterado','Tempo real inativo','Revisar perfis')):alert('Atenção',msg)
    events.appendleft((time.strftime('%d/%m/%Y %H:%M:%S'),msg));fill('events',events);notice.config(text=msg)
    try:
        tmp=log.with_suffix('.tmp');tmp.write_text(''.join(json.dumps(r)+'\n' for r in events),encoding='utf8');tmp.replace(log)
    except OSError:notice.config(text='Falha ao gravar histórico local')
aliasesfile=base/'Apelidos.json'
aliases=attempt(lambda:json.loads(aliasesfile.read_text(encoding='utf8'))) or {}
names={};pool=ThreadPoolExecutor(max_workers=3)
current=None;arp=None;known=None;prev=None;key=None;lastsec={}
def resolve(ip,mac):
    r=attempt(socket.gethostbyaddr,ip)
    if r:Q.put(('name',mac,r[0]))
def devices():
    if not current:fill('arp',None);return
    n=current;mac='-'.join(re.findall('..',n['mac'].lower()))
    rows=[('Computador',socket.gethostname(),n['ip'] or '—',mac,'Este PC')]
    for ip,m in (arp or {}).items():
        gw=ip in n['gw'].split();name=aliases.get(m) or names.get(m) or ('Gateway' if gw else 'Sem nome')
        typ='Roteador' if gw else classify(name)
        rows.append((typ,name,ip,m,'Gateway' if gw else 'Cache ARP'))
    fill('arp',rows)
    metrics['arp']=str(len(arp)) if arp is not None else 'Indisponível'
    if arp is None:counts['arp'].config(text='Somente este PC  •  cache ARP indisponível',fg=amber)
def pick(k):
    row=selected(k)
    if not row:messagebox.showinfo('Vigia','Selecione uma linha primeiro.')
    return row
def rename():
    row=pick('arp')
    if not row:return
    if row[-1]=='Este PC':return messagebox.showinfo('Vigia','Este PC usa o nome do Windows.')
    s=simpledialog.askstring('Apelido local','Nome do aparelho (em branco para restaurar)',initialvalue=row[1])
    if s is None:return
    aliases[row[3]]=s.strip()[:60]
    try:aliasesfile.write_text(json.dumps(aliases),encoding='utf8')
    except OSError:messagebox.showwarning('Vigia','Não foi possível salvar o apelido.')
    devices()
def router():
    gw=next((x for x in (current or {}).get('gw','').split() if re.fullmatch(r'[0-9.]+',x)),None)
    if not gw or not ipaddress.ip_address(gw).is_private:return messagebox.showinfo('Vigia','Gateway IPv4 privado indisponível.')
    if messagebox.askyesno('Roteador',f'Abrir http://{gw} no navegador? A remoção de aparelhos exige login e confirmação no roteador.'):webbrowser.open('http://'+gw)
def asyncjob(kind,fn):
    threading.Thread(target=lambda:Q.put((kind,attempt(fn))),daemon=True).start()
def disconnect():
    r=pick('arp')
    if not r:return
    if r[-1]!='Este PC':return router()
    if not current or not current['wifi']:return messagebox.showinfo('Vigia','A interface exibida não é Wi-Fi.')
    iface=current['name']
    if messagebox.askyesno('Desconectar este PC',f'Desconectar este computador de {iface}? A internet e sessões remotas poderão cair.',default='no'):
        asyncjob('Wi-Fi • desconexão solicitada',lambda:run('netsh.exe','wlan','disconnect','interface='+iface) is not None)
def stopservice():
    r=pick('svc')
    if not r:return
    if r[2]!='Permitida':return messagebox.showinfo('Vigia','Este serviço está protegido ou não aceita parada.')
    name=r[1]
    if messagebox.askyesno('Parar serviço',f'Parar {r[0]} ({name})? Aplicativos associados podem deixar de funcionar.',default='no'):
        asyncjob('Serviço parado • '+name,lambda:action("$s=Get-Service -Name "+quote(name)+";if(!$s.CanStop -or ($s.DependentServices | Where-Object {$_.Status -eq 'Running'})){throw 'blocked'};Stop-Service -InputObject $s -ErrorAction Stop;$s.Refresh();if($s.Status -ne 'Stopped'){throw 'pending'}"))
def closesmb():
    r=pick('smb')
    if not r:return
    if r[2]!='0' or not r[3].isdigit():return messagebox.showinfo('Vigia','Sessão protegida.')
    if messagebox.askyesno('Encerrar compartilhamento',f'Encerrar a sessão SMB de {r[1]} em {r[0]}?',default='no'):
        asyncjob('Sessão SMB encerrada • '+r[0],lambda:action("$s=Get-SmbSession -SessionId "+r[3]+";if(!$s -or $s.NumOpens -ne 0 -or $s.ClientComputerName -ne "+quote(r[0])+"){throw 'blocked'};Close-SmbSession -SessionId $s.SessionId -Confirm:$false"))
def test_speed():
    if messagebox.askyesno('Teste de internet','Transferir cerca de 20 MB de dados de teste com speed.cloudflare.com? O serviço verá seu IP público.'):
        global speed_result
        speed_result='Medindo a conexão';draw();asyncjob('speed',measure)
for k,text,fn in [('arp','Desconectar…',disconnect),('arp','Apelido',rename),('arp','Roteador',router),('svc','Parar serviço…',stopservice),('smb','Encerrar sessão…',closesmb)]:
    button(bars[k],text,fn).pack(side='right',padx=3)
totals=[0,0];prior_cpu=None;prior_proc={};procs=None;userlist=None;choices={}
sorts['proc']=(2,True)
def profiles():
    domain=os.getenv('USERDOMAIN','—')
    rows=[]
    for u,d,status,station,i,client in userlist or [(account,domain,'Conta atual','Vigia',sid,'—')]:
        items=[p for p in procs or [] if i is not None and p['sid']==i]
        rows.append((u,d,status,station,i if i is not None else '—',client,len(items) if items else '—',round(sum(p['mem'] or 0 for p in items)/1e6,1) if items else '—'))
    if userlist and sid is not None and not any(r[4]==sid for r in rows):
        rows.append((account,domain,'Conta atual','Vigia',sid,'—','—','—'))
    fill('users',rows)
    if not userlist:counts['users'].config(text='Visão parcial  •  o Windows não forneceu a lista completa de sessões',fg=amber)
    metrics['users']=str(sum(r[2]=='Ativa' for r in rows)) if userlist and len(rows)==len(userlist) else 'Parcial'
    mode='Elevado' if elevated else 'Sem elevação'
    uptime=duration(kernel.GetTickCount64()//1000)
    profiletext.config(text=f'{domain}\\{account}     •     {socket.gethostname()}     /     Sessão {sid if sid is not None else "—"}\nVigia  ·  {mode}      |      Última entrada de teclado ou mouse há {duration(attempt(idle))}\nWindows {platform.version()}     •     Ligado há {uptime}     •     {os.cpu_count()} processadores lógicos')
def update_system(stats,items,stamp):
    global prior_cpu,prior_proc,procs,process_tick
    procs=items
    global process_org
    process_org={str(p['id']):(p['name'],company(p['name'],p.get('vendor'))) for p in items or []}
    ram,cpu,disk=stats or (None,None,None)
    pc=None
    if cpu and prior_cpu and cpu[1]>prior_cpu[1]:
        pc=max(0,min(100,100*(1-(cpu[0]-prior_cpu[0])/(cpu[1]-prior_cpu[1]))))
    prior_cpu=cpu
    resources[0]=(pc,'Ligado há '+duration(kernel.GetTickCount64()//1000))
    resources[1]=(100*ram[0]/ram[1],fmt(ram[0]/2**30)+' de '+fmt(ram[1]/2**30)+' GiB em uso') if ram and ram[1] else (None,'Sem leitura')
    resources[2]=(100*disk.used/disk.total,fmt(disk.free/2**30,0)+' GiB livres de '+fmt(disk.total/2**30,0)+' GiB') if disk and disk.total else (None,'Sem leitura')
    if stamp==process_tick:return
    process_tick=stamp
    rows=[];new={}
    for p in items or []:
        key=(p['id'],p.get('born'));value='—'
        if p.get('cpu') is not None and key[1]:
            if key in prior_proc:
                old,t=prior_proc[key]
                if stamp>t:value=round(max(0,p['cpu']-old)*100/(stamp-t)/(os.cpu_count() or 1),2)
            new[key]=p['cpu'],stamp
        rows.append((p['name'],p['id'],round((p['mem'] or 0)/1e6,1),value,p['sid'], 'Sim' if p['window'] else '—','Revisar uso' if canclose(p) else 'Sem sugestão'))
    prior_proc=new
    fill('proc',rows if items is not None else None)
    if items is not None and not filters['proc'].get():
        counts['proc'].config(text=f'{len(items)} processos visíveis')
    profiles()
def suggestions():
    global choices
    choices={};rows=[];groups={}
    for p in procs or []:
        if p['sid']==sid:groups.setdefault(p['name'].lower(),[]).append(p)
    for name,group in groups.items():
        p=next((item for item in group if canclose(item)),None)
        if not p:continue
        size=sum(item['mem'] or 0 for item in group)/1e6
        r=('Aplicativo',p['name'],f'{size:.1f} MB · {len(group)} proc.',apps[name])
        choices[r[:2]]=p;rows.append(r)
    rows.sort(key=lambda r:-float(r[2].split()[0]))
    for title,name,flag in data.get('svc') or []:
        if flag=='Permitida' and name.lower() in optional:
            r=('Serviço',name,'Em execução',optional[name.lower()])
            choices[r[:2]]=(title,name,flag);rows.append(r)
    for r in data.get('smb') or []:
        if str(r[2])=='0':
            item=('Sessão SMB',str(r[3]),'0 arquivos abertos',f'Confirme se {r[0]} ainda usa o compartilhamento.')
            choices[item[:2]]=r;rows.append(item)
    global tip_count
    fill('tips',rows);tip_count=len(rows) if procs is not None or data.get('svc') is not None or data.get('smb') is not None else None
    missing=[name for name,v in [('processos',procs),('serviços',data.get('svc')),('SMB',data.get('smb'))] if v is None]
    counts['tips'].config(text=(f'{len(rows)} itens para revisar' if rows else 'Sem sugestões nos dados disponíveis')+('   •   Sem leitura de '+', '.join(missing) if missing else ''),fg=amber if missing else teal)
def review_item(k):
    r=pick(k)
    if not r:return
    if k=='proc':
        p=next((p for p in procs or [] if str(p['id'])==r[1] and p['name']==r[0]),None)
    else:
        p=choices.get(r[:2])
        if p and r[0]!='Aplicativo':
            target='svc' if r[0]=='Serviço' else 'smb'
            filters[target].set('');show(target)
            for i,row in enumerate(tables[target].rows):
                if tuple(map(str,row[:len(p)]))==tuple(map(str,p)):
                    tables[target].see(i);break
            return
    if not p or not canclose(p):return messagebox.showinfo('Vigia','Nenhuma janela elegível para fechamento neste processo.')
    name=p['name']
    if messagebox.askyesno('Revisar aplicativo',f"{name}  •  PID {p['id']}\n\n{apps[name.lower()]} Salve seu trabalho.\n\nSolicitar o fechamento normal da janela?",default='no'):
        asyncjob('Fechamento solicitado • '+name,lambda:request_window(p))
button(bars['tips'],'Revisar seleção',lambda:review_item('tips'),True).pack(side='right')
button(bars['proc'],'Fechar janela…',lambda:review_item('proc')).pack(side='right')
def receive(kind,*args):
    global speed_result
    global prev,current,key,known,arp,lastsec
    x=args[0]
    if kind=='net':
        current=n=x;stamp=args[1];clock.config(text='Atualizado às '+time.strftime('%H:%M:%S'))
        new=(n['name'],n['ip'],n['gw']) if n else None
        if key!=new:
            if key and new is None:offline_event()
            prev=known=arp=None;points.clear();names.clear();key=new;event('Rede conectada • '+n['name'] if n else 'Rede desconectada')
            speed_result='Teste de velocidade';devices()
        if current_page=='home':subtitle.config(text=home_caption())
        metrics['link']=(f"{n['speed']/1e6:g} Mbps").replace('.',',') if n and n.get('speed',0)>0 else '—'
        rates=[max(0,(n[k]-prev[1][k])*8/1e6/(stamp-prev[0])) for k in ('rx','tx')] if n and prev else []
        if rates:points.append(rates)
        for j,k in enumerate(('rx','tx')):metrics[k]=throughput(rates[j] if rates else None)
        global totals
        if rates:
            for j,k in enumerate(('rx','tx')):totals[j]+=max(0,n[k]-prev[1][k])
        prev=(stamp,n) if n else None
    elif kind=='arp':
        arp=x
        if x is not None:
            for ip,m in x.items():
                if known is not None:
                    if ip in known and known[ip]!=m:event(f'MAC alterado em {ip} • {known[ip]} → {m}')
                    elif m not in known.values():event(f'Novo MAC observado • {ip} • {m}')
                if m not in names and m not in aliases:
                    names[m]='';pool.submit(resolve,ip,m)
            if known is None:known={}
            known.update(x)
        devices()
    elif kind=='name':names[x]=args[1];devices()
    elif kind=='tcp':fill('tcp',x);fill('ports',args[1])
    elif kind=='users':
        global userlist
        userlist=x;profiles()
    elif kind=='system':update_system(*args)
    elif kind=='svc':
        service_org.clear();service_org.update({v['name']:company(v['name'],v.get('vendor')) for v in x or []})
        protected={'windefend','mpssvc','bfe','wscsvc','securityhealthservice','rpcss','eventlog','samss','lsm','dcomlaunch','dhcp','dnscache','wlanSvc'.lower(),'sense','wdnissvc','wuauserv','cryptsvc','winmgmt','schedule','lanmanworkstation'}
        fill('svc',None if x is None else [(s['title'],s['name'],'Permitida' if s['can'] and s['name'].lower() not in protected and re.fullmatch(r'[\w.-]+',s['name']) else 'Protegida') for s in x])
    elif kind=='smb':fill('smb',None if x is None else [(s['ClientComputerName'],s['ClientUserName'],s['NumOpens'],s['sid']) for s in x])
    elif kind=='sec':
        for k in ('fw','av'):
            v=(x or {}).get(k,'Indisponível');metrics[k]=v
            if v in ('Revisar perfis','Tempo real inativo') and lastsec.get(k)!=v:event(k.upper()+' • '+v)
        lastsec=x or {}
    elif kind=='speed':
        speed_result=f'↓ {fmt(x[0])}   ↑ {fmt(x[1])} Mbps' if x else 'Teste indisponível'
        event('Internet • '+speed_result)
    else:
        if x:event(kind)
        else:messagebox.showwarning('Vigia','A ação não foi confirmada. Verifique as permissões e o estado atual.')
        refresh.set()
    if kind in ('svc','smb','system'):suggestions()
    if kind=='system':record_sample();observe_usage()
import base64,io,unicodedata,winreg
from PIL import ImageOps
updates=pages['updates']
updating=False
checking=False
storeq=queue.Queue()
packages=[]
details=''
art={}
def winget_path():
    return str(Path(os.environ['USERPROFILE'])/'AppData/Local'/'Microsoft'/'WindowsApps'/'winget.exe')
def normalized(v):
    return ''.join(ch for ch in unicodedata.normalize('NFKD',v.lower()) if ch.isalnum() and ord(ch)<128)
def parse_packages(raw):
    lines=re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]','',raw).splitlines()
    found={};missing=False
    for i,line in enumerate(lines):
        if not i or not re.fullmatch(r'\s*-{8,}\s*',line):continue
        header=lines[i-1].strip()
        cols=list(re.finditer(r'\S+',header))
        if len(cols)<4 or normalized(cols[1].group()) not in ('id','identificador'):continue
        pos=[c.start() for c in cols[:5]]
        for row in lines[i+1:]:
            if not row.strip() or len(row)<pos[3]+1:break
            fields=[];start=0;offset=0
            for j,ch in enumerate(row):
                if offset in pos[1:]:
                    fields.append(row[start:j].strip());start=j
                offset+=2 if unicodedata.east_asian_width(ch) in ('F','W') else 1
            fields.append(row[start:].strip())
            if len(fields)<4:break
            name,pid,installed,new=fields[:4];src=fields[4] if len(fields)>4 else ''
            if not pid or not new or not installed or not name:break
            if ' ' in pid or ' ' in new or not re.fullmatch(r'[\w.()+_\-…]+',pid):
                if re.match(r'^\d+\s',row):break
                missing=True;continue
            if name.lower() in ('name','nome') and pid.lower()=='id':break
            found[(pid,src)]=(name,pid,installed,new,src)
        break
    if not found and not any(t in normalized(raw) for t in ('noupgradeavailable','noavailableupgrade','noinstalledpackagefound','nenhumaatualizacao','nenhumatualizacao','nenhumpacoteinstalado','naohaatualizacao','naoexisteatualizacao')):
        raise ValueError('Não foi possível identificar a lista de atualizações.')
    if re.search('failed when searching source|falha ao pesquisar|failed to open source',raw,re.I):
        if not found:raise ValueError('Falha ao consultar as fontes.')
        missing=True
    return sorted(found.values(),key=lambda r:r[0].casefold()),missing
def icon_files():
    items={}
    for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive,r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',0,winreg.KEY_READ|view) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key,winreg.EnumKey(key,i)) as sub:
                                name=winreg.QueryValueEx(sub,'DisplayName')[0]
                                path=os.path.expandvars(winreg.QueryValueEx(sub,'DisplayIcon')[0])
                                path=re.sub(r',\s*-?\d+$','',path).strip(' "')
                                if re.match(r'^[A-Za-z]:\\',path) and path.lower().endswith(('.exe','.ico')) and kernel.GetDriveTypeW(path[:3])==3:
                                    items[normalized(name)]=path
                        except (OSError,TypeError):pass
            except OSError:pass
    return items
def load_icons(rows):
    paths=icon_files();selected={}
    for app,pid,*_ in rows:
        key=normalized(app)
        path=paths.get(key) or next((v for n,v in paths.items() if len(key)>=5 and n.startswith(key) and n[len(key):len(key)+1].isdigit()),None)
        if path:selected[pid]=path
    if not selected:return {}
    script=r"""Add-Type -AssemblyName System.Drawing
$out=@{}
$paths=[Console]::ReadLine() | ConvertFrom-Json
foreach($pair in $paths.psobject.Properties){
 try{
 $ico=[Drawing.Icon]::ExtractAssociatedIcon($pair.Value)
 $bmp=$ico.ToBitmap()
 $ms=New-Object IO.MemoryStream
 $bmp.Save($ms,[Drawing.Imaging.ImageFormat]::Png)
 $out[$pair.Name]=[Convert]::ToBase64String($ms.ToArray())
 $ms.Dispose();$bmp.Dispose();$ico.Dispose()
 }catch{}
}
$out | ConvertTo-Json -Compress"""
    return json.loads(sp.check_output([str(system/'WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile','-NonInteractive','-Command',script],input=(json.dumps(selected)+'\n').encode(),creationflags=sp.CREATE_NO_WINDOW,stderr=sp.DEVNULL,timeout=18))
def read_percent(line):
    line=re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]','',line)
    m=re.search(r'(\d+(?:[.,]\d+)?)\s*([KMGT]?i?B)\s*/\s*(\d+(?:[.,]\d+)?)\s*([KMGT]?i?B)\b',line,re.I)
    if m:
        def size(v,u):return float(v.replace(',','.'))*1024**'BKMGT'.index(u[0].upper())
        total=size(m[3],m[4])
        if total:return ('Download',min(100,int(100*size(m[1],m[2])/total)))
    m=re.search(r'(?<![\d.])(100|\d{1,2})(?:[.,]\d+)?\s*%',line)
    if m:return ('Progresso',int(m[1]))
    if re.search('starting package install|iniciando a instala|installer hash|hash do instalador',line,re.I):return ('Instalando',None)
def stream_install(command,pid):
    import codecs
    decoder=codecs.getincrementaldecoder('utf8')('replace')
    chunks=[];pending='';last=None
    with sp.Popen(command,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,creationflags=sp.CREATE_NO_WINDOW) as proc:
        while True:
            block=proc.stdout.read1(8192)
            chunk=decoder.decode(block,final=not block)
            chunks.append(chunk)
            parts=re.split(r'[\r\n]',pending+chunk)
            pending=parts.pop() if block else ''
            for line in parts:
                state=read_percent(line)
                if state and state!=last:
                    storeq.put(('percent',(pid,*state)));last=state
            if not block:break
        return proc.wait() & 0xffffffff,''.join(chunks)
def invoke_winget(args):
    if '--silent' in args:return stream_install([winget_path(),*args],args[args.index('--id')+1])

    p=sp.run([winget_path(),*args],stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,creationflags=sp.CREATE_NO_WINDOW,timeout=120 if args[0]=='upgrade' and '--silent' not in args else None)
    return p.returncode & 0xffffffff,p.stdout.decode('utf-8-sig','replace')
def eligible(row):
    pid,source=row[1],row[4]
    return '…' not in pid+source and not pid.startswith('-') and not source.startswith('-')
issues={}
def version_ok(installed,target):
    if installed==target:return True
    if not all(re.fullmatch(r'\d+(?:\.\d+)*',v) for v in (installed,target)):return False
    def numbers(v):
        a=list(map(int,v.split('.')))
        while a and not a[-1]:a.pop()
        return a
    return numbers(installed)>=numbers(target)
def blocked_by_app(pid,since):
    folder=Path(os.environ['USERPROFILE'])/'AppData/Local/Packages/Microsoft.DesktopAppInstaller_8wekyb3d8bbwe/LocalState/DiagOutputDir'
    for path in sorted(folder.glob('WinGet-*.log'),reverse=True)[:8]:
        if path.stat().st_mtime<since-.2:continue
        with path.open(encoding='utf-8-sig',errors='replace') as f:
            content=f.read(2000000)
        if '--id '+pid+' --exact' in content and '0x80073d02' in content.lower():return True
    return False
def confirm_version(row,logs):
    name,pid,old,new,source=row
    for delay in (0.3,1.2):
        time.sleep(delay)
        code,out=invoke_winget(['list','--id',pid,'--exact','--disable-interactivity']+(['--source',source] if source else []))
        logs.append(out)
        if not code:
            for line in out.splitlines():
                match=re.search(r'(?<!\S)'+re.escape(pid)+r'\s+(\S+)',line,re.I)
                if match and version_ok(match[1],new):return True
    return False
def install_checked(row,logs):
    pid=row[1]
    args=['upgrade','--id',pid,'--exact']
    if row[4]:args+=['--source',row[4]]
    since=time.time()
    code,out=invoke_winget(args+['--silent','--accept-package-agreements','--accept-source-agreements'])
    logs.append(f'{row[0]} • 0x{code:08X}\n'+out)
    if '0x80073d02' in out.lower() or attempt(blocked_by_app,pid,since):
        return '0x80073D02 • Feche '+row[0]+' completamente e tente novamente.'
    if code:return f'Erro 0x{code:08X} • Consulte os detalhes.'
    storeq.put(('percent',(pid,'Verificando',None)))
    if confirm_version(row,logs):return ''
    return 'Versão não confirmada. Feche o aplicativo e verifique novamente.'
def store_worker(item,accept,jobs):
    logs=[];result='';confirmed=set();errors={}
    try:
        if item is not None:
            code,out=invoke_winget(['source','update']);logs.append(out)
            if code:
                result=f'Falha ao atualizar fontes (0x{code:08X})'
                storeq.put(('skip',jobs))
            else:
                for index,row in enumerate(jobs,1):
                    storeq.put(('active',(row,index,len(jobs))))
                    try:reason=install_checked(row,logs)
                    except Exception as exc:reason='Não foi possível confirmar a atualização. '+str(exc)
                    if reason:errors[row[1]]=reason
                    else:confirmed.add(row[1])
                    logs.append(row[0]+' • '+(reason or 'Versão confirmada'))
                    displayed=threading.Event()
                    storeq.put(('complete',(row,reason,displayed)))
                    displayed.wait(5)
                result=f'{len(confirmed)} de {len(jobs)} confirmados' if errors else 'Atualização confirmada'
            storeq.put(('finished',result))
        code,out=invoke_winget(['upgrade','--disable-interactivity']+(['--accept-source-agreements'] if accept else []))
        logs.append(out)
        if code==0x8a15002b and not re.search('failed|falha|error|erro',out,re.I):rows,partial=[],False
        elif code:raise RuntimeError(f'Consulta indisponível (0x{code:08X})')
        else:rows,partial=parse_packages(out)
        if any(r[1] in confirmed for r in rows):result='Confira as versões ainda pendentes'
        storeq.put(('results',(rows,partial,result,'\n'.join(logs))))
        if rows:storeq.put(('icons',attempt(load_icons,rows) or {}))
    except Exception as exc:
        storeq.put(('failed',(str(exc),'\n'.join(logs))))
    finally:storeq.put(('done',None))
def start_store(item=None,accept=False,scheduled=False):
    global checking,updating
    if 'diagnosis' in busy:
        storestatus.config(text='Aguarde o diagnóstico e clique em Verificar novamente.',fg=amber)
        return
    if checking or updating or 'package' in busy:return
    jobs=[]
    if item is not None:
        if item=='all':
            jobs=[row for row in packages if eligible(row)]
            if not jobs:return
            target=f'os aplicativos da lista com ID completo ({len(jobs)} de {len(packages)}), um por vez'
        else:
            if not eligible(item):return
            jobs=[item];target=item[0]+' ('+item[1]+')'
        warning='Feche antes o ChatGPT e o Codex se estiverem abertos. ' if any(j[1]=='OpenAI.ChatGPT' for j in jobs) else ''
        if any(j[1]=='Anthropic.Claude' for j in jobs):warning+='Saia também do Claude, inclusive na bandeja do Windows. '
        if warning:warning+='Mantenha o Vigia aberto.\n\n'
        if not scheduled and not messagebox.askyesno('Confirmar atualização',f'{warning}Atualizar {target}?\n\nO Vigia atualizará as fontes e executará a instalação silenciosa. Ao continuar, você aceita os contratos dos pacotes e das fontes. Salve seu trabalho antes de prosseguir.',default='no'):return
    if accept and not messagebox.askyesno('Fontes do WinGet','Aceitar os contratos das fontes do WinGet e consultar novamente? Nenhum aplicativo será instalado nesta etapa.',default='no'):return
    checking=True;updating=item is not None
    storestatus.config(text='Buscando atualizações…' if not updating else 'Atualizando '+('aplicativos…' if item=='all' else item[0]+'…'),fg=sky)
    for b in [launch,scan,*rowbuttons]:b.config(state='disabled')
    retry.pack_forget()
    if jobs:
        storestatus.config(text='Atualizando fontes…')
        for row in jobs:
            rowparts[row][0].config(text='Na fila',disabledforeground=mut)
            for part in rowparts[row][2].winfo_children():
                if isinstance(part,tk.Label) and part['fg']==amber:part.pack_forget()
    threading.Thread(target=store_worker,args=(item,accept,jobs),daemon=True).start()
    root.after(100,store_poll)
def store_poll():
    global updating,checking,packages,details
    while not storeq.empty():
        kind,v=storeq.get()
        if kind=='active':
            row,index,count=v
            btn,meter,tile=rowparts[row]
            issues.pop(row[1],None)
            btn.config(text='Preparando  0%',disabledforeground=teal,bg=('#d1f5ef' if light else '#183e40'))
            meter.pack(fill='x',padx=(0,6),pady=(0,10));meter.configure(value=0,maximum=100)
            storestatus.config(text=f'{index} de {count}  ·  {row[0]}',fg=teal)
            listing.update_idletasks()
            top=tile.winfo_y();bottom=top+tile.winfo_height()
            if top<listing.canvasy(0) or bottom>listing.canvasy(listing.winfo_height()):
                listing.yview_moveto(top/max(1,inner.winfo_height()))
        elif kind=='percent':
            pid,stage,value=v
            for row,(btn,meter,_) in rowparts.items():
                if row[1]!=pid or not meter.winfo_manager():continue
                previous=int(float(meter['value']))
                if stage=='Verificando':pct=95
                elif stage=='Instalando':pct=80
                elif stage=='Download':pct=round(value*.75)
                else:pct=80+round(value*.14) if previous>=80 else round(value*.75)
                pct=max(previous,min(pct,95))
                meter.configure(value=pct)
                btn.config(text=f'{stage}  {pct}%')
                break
        elif kind=='complete':
            row,reason,displayed=v
            btn,meter,_=rowparts[row]
            if reason:
                issues[row[1]]=reason
                meter.pack_forget()
                btn.config(text='Pendente',disabledforeground=amber,bg=line)
                audit(row[0]+' • '+reason)
            else:
                meter.configure(value=100)
                btn.config(text='✓ 100%',disabledforeground=teal,bg=line)
                event('WinGet • '+row[0]+' • Versão '+row[3]+' ou superior confirmada')
            def hide_bar(m=meter,done=displayed):
                if m.winfo_exists():m.pack_forget()
                done.set()
            root.after(650 if not reason else 1,hide_bar)
        elif kind=='skip':
            for row in v:rowparts[row][0].config(text='Não iniciado',disabledforeground=amber)
        elif kind=='finished':
            audit('WinGet • '+v);storestatus.config(text='Conferindo versões…')
        elif kind=='results':
            packages,partial,result,details=v
            snapshot['updates']=len(packages) if not partial else None
            msg=(str(len(packages))+' atualizações disponíveis' if len(packages)!=1 else '1 atualização disponível') if packages else 'Tudo atualizado'
            for key in list(issues):
                if not any(row[1]==key for row in packages):issues.pop(key,None)
            if any('0x80073D02' in reason for reason in issues.values()):msg='Feche os aplicativos indicados e tente novamente.'
            if partial:msg+=' • Lista parcial'
            storestatus.config(text=(result+'  ·  ' if result else '')+msg,fg=amber if issues or partial or 'Falha' in result or 'não concluída' in result else teal)
            paint_store()
        elif kind=='icons':
            for pid,encoded in v.items():
                try:art[pid]=ImageTk.PhotoImage(ImageOps.contain(Image.open(io.BytesIO(base64.b64decode(encoded))),(38,38)))
                except Exception:pass
            for pid,lbl in iconlabels.items():
                if pid in art:lbl.config(image=art[pid],text='',width=44,height=44,bg=card)
        elif kind=='failed':
            snapshot['updates']=None;msg,out=v;details=msg+'\n'+out
            storestatus.config(text='Não foi possível consultar o WinGet',fg=amber)
            paint_store('Confira os detalhes e tente novamente.')
            if re.search('contrato|agreement|termos',out,re.I):retry.pack(side='right',padx=5)
        elif kind=='done':
            updating=checking=False
            for b in rowbuttons:
                if b['text'] in ('Atualizar','Tentar novamente'):b.config(state='normal')
            scan.config(state='normal')
            launch.config(state='normal' if any(map(eligible,packages)) else 'disabled')
    if checking:root.after(100,store_poll)
def show_log():
    win=tk.Toplevel(root,bg=bg);win.title('WinGet • Detalhes')
    output=tk.Text(win,width=86,height=26,bg=side,fg=fg,wrap='word',font=('Consolas',10),padx=12,pady=12)
    output.pack(fill='both',expand=True);output.insert('end',details or 'Nenhum resultado ainda.');output.config(state='disabled')
    button(win,'Fechar',win.destroy).pack(side='right',padx=10,pady=10)
banner=box(updates,card);banner.pack(fill='x')
launch=button(banner,'Atualizar todos',lambda:start_store('all'),True);launch.pack(side='right',padx=14,pady=18);launch.config(state='disabled')
label(banner,'Aplicativos',16,fg,True).pack(anchor='w',padx=16,pady=(10,0))
storestatus=label(banner,'Consultando o WinGet…',10,sky);storestatus.pack(fill='x',padx=16,pady=(0,12))
toolbar=box(updates);toolbar.pack(fill='x',pady=10)
scan=button(toolbar,'Verificar novamente',start_store);scan.pack(side='left')
button(toolbar,'Detalhes',show_log).pack(side='right')
retry=button(toolbar,'Revisar fontes…',lambda:start_store(accept=True))
holder=box(updates);holder.pack(fill='both',expand=True)
listing=tk.Canvas(holder,bg=bg,bd=0,highlightthickness=0,width=100,height=80)
scroll=ttk.Scrollbar(holder,command=listing.yview);scroll.pack(side='right',fill='y')
listing.config(yscrollcommand=scroll.set);listing.pack(fill='both',expand=True)
inner=box(listing);window=listing.create_window(0,0,window=inner,anchor='nw')
listing.bind('<Configure>',lambda e:listing.itemconfigure(window,width=e.width))
inner.bind('<Configure>',lambda e:listing.configure(scrollregion=listing.bbox('all')))
rowbuttons=[];iconlabels={};rowparts={}
st.configure('App.Horizontal.TProgressbar',troughcolor=line,background=teal,lightcolor=teal,darkcolor=teal,bordercolor=card,borderwidth=0,thickness=10)
def wheel(e):listing.yview_scroll(-int(e.delta/120),'units')
listing.bind('<MouseWheel>',wheel)
def paint_store(empty='Nenhum aplicativo pendente.'):
    for _,meter,_ in rowparts.values():meter.stop()
    for widget in inner.winfo_children():widget.destroy()
    rowparts.clear();rowbuttons.clear();iconlabels.clear();listing.yview_moveto(0)
    if not packages:label(inner,empty,12,mut).pack(pady=36)
    for i,row in enumerate(packages):
        name,pid,old,new,source=row
        tile=box(inner,card);tile.pack(fill='x',pady=(0,8))
        avatar=label(tile,name[:1].upper(),18,fg,True)
        avatar.config(bg=['#235268','#46416e','#225747','#704445'][i%4],width=3,height=1,anchor='center',pady=7)
        avatar.pack(side='left',padx=16,pady=16);iconlabels[pid]=avatar
        b=button(tile,'Atualizar',lambda row=row:start_store(row));b.config(state='disabled');b.pack(side='right',padx=16);rowbuttons.append(b)
        if not eligible(row):b.config(state='disabled',text='ID incompleto')
        label(tile,name,12,fg,True).pack(fill='x',pady=(9,0))
        label(tile,old+'   →   '+new,10,teal,True).pack(fill='x')
        label(tile,pid+('   ·   '+source if source else ''),9,mut).pack(fill='x',pady=(0,9))
        if pid in issues:
            label(tile,issues[pid],9,amber,True).pack(fill='x',pady=(0,8))
            if eligible(row):b.config(text='Tentar novamente')
        meter=ttk.Progressbar(tile,mode='determinate',style='App.Horizontal.TProgressbar',length=100)
        rowparts[row]=(b,meter,tile)
        for widget in [tile,*tile.winfo_children()]:widget.bind('<MouseWheel>',wheel)

import tempfile,queue
from collections import Counter
current_page='home';loaders={};busy=set();extraq=queue.Queue();bannertexts={}
db=sqlite3.connect(base/'Vigia.sqlite',timeout=2)
db.executescript("""CREATE TABLE IF NOT EXISTS samples(t INTEGER,cpu REAL,ram REAL,disk REAL,rx INTEGER,tx INTEGER);
CREATE TABLE IF NOT EXISTS alerts(t INTEGER,level TEXT,msg TEXT);
CREATE TABLE IF NOT EXISTS latency(t INTEGER,host TEXT,ms REAL);
CREATE TABLE IF NOT EXISTS appusage(day TEXT,app TEXT,rx INTEGER,tx INTEGER,PRIMARY KEY(day,app));
CREATE TABLE IF NOT EXISTS changes(t INTEGER,action TEXT);
CREATE INDEX IF NOT EXISTS smtime ON samples(t);""")
def now():return int(time.time())
def stamp(t):return time.strftime('%d/%m/%Y %H:%M',time.localtime(t))
def audit(msg):
    db.execute('INSERT INTO changes VALUES (?,?)',(now(),msg));db.commit();event(msg)
def alert(level,msg):
    db.execute('INSERT INTO alerts VALUES (?,?,?)',(now(),level,msg));db.commit()
    metrics['alerts']=str(readings('SELECT count(*) FROM alerts')[0][0])
    if cfg['native'] and tray_ready:tray_message(level,msg)
    if current_page=='alerts':load_page('alerts')
    toast(msg,amber if level!='Informação' else sky)
def job(key,fn,done,fail=None):
    if key in busy:return
    busy.add(key)
    def worker():
        try:extraq.put((key,done,fn(),False))
        except Exception as exc:extraq.put((key,fail,str(exc)[:350],True))
    threading.Thread(target=worker,daemon=True).start()
def tick_extra():
    try:
        while not extraq.empty():
            key,fn,val,bad=extraq.get();busy.discard(key)
            if fn:fn(val)
            elif bad:messagebox.showwarning('Vigia',val)
    finally:root.after(200,tick_extra)
views={'security','health','firewall','threats','signatures','storage'}
boards={};toolsbar={};searches={};modes={};offsets={};draw_jobs={}
accent='#e3efff' if light else '#173749'
greenbg='#d8f4eb' if light else '#123c39'
warmbg='#fff0cf' if light else '#453521'
soft='#f1f5fa' if light else '#1d2d40'
def ink(w,s,size=10,color=fg,bold=False):
    return tk.Label(w,text=s,bg=w['bg'],fg=color,font=('Segoe UI Semibold' if bold else 'Segoe UI',size),anchor='w',justify='left',bd=0,padx=0,pady=0)
def words(w,s,size=10,color=mut,bold=False,margin=0,space=(0,0)):
    q=ink(w,s,size,color,bold);q.config(wraplength=420)
    q.pack(fill='x',padx=margin,pady=space)
    q.bind('<Configure>',lambda e:q.configure(wraplength=max(105,e.width-4)) if int(q['wraplength'])!=max(105,e.width-4) else None)
    return q
def emblem(w,code,color=sky):
    return tk.Label(w,image=symbol(code,color),bg=w['bg'],borderwidth=0,padx=0,pady=0)
def tag(w,title_,color=sky):
    t=ink(w,title_,9,color,True);t.config(bg=greenbg if color==teal else warmbg if color==amber else accent if color==sky else line,padx=9,pady=4)
    return t
def divider(w):
    tk.Frame(w,bg=line,height=1).pack(fill='x',pady=10)
def stack(w,col=bg,space=(0,12)):
    b=box(w,col);b.pack(fill='x',pady=space);return b
def panel(w,shade=card,pad=17):
    edge=tk.Frame(w,bg=shade,bd=0)
    for x,y,anchor,start in [(0,0,'nw',90),(1,0,'ne',0),(1,1,'se',270),(0,1,'sw',180)]:
        corner=tk.Canvas(edge,width=10,height=10,bd=0,highlightthickness=0,bg=w['bg'])
        corner.place(relx=x,rely=y,anchor=anchor)
        corner.create_oval(-10*x,-10*y,20-10*x,20-10*y,outline='',fill=shade)
    f=box(edge,shade);f.pack(fill='both',expand=True,padx=pad,pady=pad)
    return edge,f
def single(w,shade=card,pad=17):
    e,f=panel(w,shade,pad);e.pack(fill='x',pady=(0,12));return f
def cols(w,count,shade=card,pad=16):
    b=stack(w);items=[]
    for j in range(count):
        b.columnconfigure(j,weight=1,uniform='c')
        e,f=panel(b,shade,pad);e.grid(row=0,column=j,sticky='nsew',padx=(0 if not j else 6,0 if j==count-1 else 6));items.append(f)
    return items
def heading(w,code,title_,color=sky,extra='',extra_color=mut):
    b=stack(w,w['bg'],(0,9))
    badge=emblem(b,code,color);badge.configure(bg=greenbg if color==teal else warmbg if color==amber else accent,width=32,height=32);badge.pack(side='left',padx=(0,10))
    if extra:tag(b,extra,extra_color).pack(side='right')
    ink(b,title_,12,fg,True).pack(side='left',fill='x',expand=True)
def strip(w,title_,right=''):
    b=stack(w,bg,(5,10))
    ink(b,title_,12,fg,True).pack(side='left')
    if right:ink(b,right,9,mut).pack(side='right')
def action_button(w,title_,fn,primary=False):
    b=button(w,title_,fn,primary)
    b.config(font=('Segoe UI Semibold',10),padx=12,pady=7,relief='flat')
    return b
def area(w):
    outer=box(w);outer.pack(fill='both',expand=True)
    c=tk.Canvas(outer,bg=bg,bd=0,highlightthickness=0,width=1,height=1,yscrollincrement=16)
    bar=ttk.Scrollbar(outer,orient='vertical',command=c.yview)
    bar.pack(side='right',fill='y');c.pack(fill='both',expand=True,padx=(0,7))
    f=box(c);item=c.create_window(0,0,anchor='nw',window=f)
    c.config(yscrollcommand=bar.set)
    c.bind('<Configure>',lambda e:c.itemconfig(item,width=e.width))
    f.bind('<Configure>',lambda e:c.configure(scrollregion=(0,0,e.width,max(e.height,c.winfo_height()))))
    return c,f
def move_view(evt):
    k=current_page
    if k not in boards:return
    c,_=boards[k]
    if str(evt.widget).startswith(str(c)) and not isinstance(evt.widget,(ttk.Combobox,tk.Scale)):
        c.yview_scroll(-int(evt.delta/120)*3,'units')
root.bind_all('<MouseWheel>',move_view,add='+')
def split_view(k):
    p=pages[k];line1=stack(p,bg,(0,10));toolsbar[k]=line1
    bannertexts[k]=ink(line1,'',10,mut)
    bannertexts[k].pack(side='left',fill='x',expand=True)
    if k in ('firewall','security','threats'):
        action_button(line1,'Segurança do Windows  ↗',lambda:os.startfile('windowsdefender:')).pack(side='right')
    if k=='health':action_button(line1,'Sobre este PC  ↗',lambda:settings_uri('about')).pack(side='right')
    if k=='storage':action_button(line1,'Analisar arquivos',lambda:show('clean')).pack(side='right')
    if k in ('signatures','threats','health','firewall','security'):
        searches[k]=tk.StringVar()
        if k in ('signatures','threats'):
            b=stack(p)
            field=box(b,card);field.pack(side='left',fill='x',expand=True,padx=(0,10))
            emblem(field,0xe721).pack(side='left',padx=10)
            entry=tk.Entry(field,textvariable=searches[k],font=('Segoe UI',11),relief='flat',bg=card,fg=fg,insertbackground=teal,width=15)
            entry.pack(side='left',fill='x',expand=True,ipady=8)
            action_button(field,'×',lambda:searches[k].set('')).pack(side='right')
            modes[k]=tk.StringVar(value='Todas')
            opt=['Todas','Sem assinatura','Válidas','Outras'] if k=='signatures' else ['Todas','Ação bem-sucedida','Revisar']
            for optname in opt:
                tk.Radiobutton(b,text=optname,variable=modes[k],value=optname,indicatoron=False,bg=card,fg=fg,selectcolor=accent,activebackground=line,activeforeground=fg,font=('Segoe UI Semibold',10),relief='flat',offrelief='flat',bd=0,padx=11,pady=8,cursor='hand2').pack(side='left',padx=2)
            for var in (searches[k],modes[k]):var.trace_add('write',lambda *a:reset_view(k))
    boards[k]=area(p);offsets[k]=0
def reset_view(k):
    offsets[k]=0;boards[k][0].yview_moveto(0)
    if k in draw_jobs:root.after_cancel(draw_jobs.pop(k))
    draw_jobs[k]=root.after(120,lambda:build_view(k))
def mini_bar(w,pct,color=teal):
    c=tk.Canvas(w,height=7,bg=line,bd=0,highlightthickness=0,width=1);c.pack(fill='x',pady=(10,4))
    c.bind('<Configure>',lambda e:(c.delete('all'),c.create_rectangle(0,0,e.width*max(0,min(100,pct))/100,7,fill=color,outline='')))
def copy_text(v):
    root.clipboard_clear();root.clipboard_append(v)
def profile_check(f,row,first=False):
    name,state,weight,tip=row
    if not first:divider(f)
    color={'Atendido':teal,'Revisar':amber}.get(state,mut)
    b=stack(f,f['bg'],(0,2))
    tag(b,{'Atendido':'Ativo' if name.startswith('Firewall') else 'OK','Revisar':'Revisar','Sem leitura':'Indisponível'}[state],color).pack(side='right')
    words(b,name,10,fg,True,space=(3,1))
    words(f,str(weight)+' pontos'+('   •   '+tip if state=='Revisar' else ''),9,amber if state=='Revisar' else mut)
def overview(w,rows):
    ok=sum(r[2] for r in rows if r[1]=='Atendido');unknown=sum(r[2] for r in rows if r[1]=='Sem leitura')
    issue=sum(r[1]=='Revisar' for r in rows)
    f=single(w);ring=tk.Canvas(f,bg=card,width=128,height=128,bd=0,highlightthickness=0)
    ring.pack(side='left',padx=(0,22))
    ring.create_oval(10,10,118,118,outline=line,width=10)
    for start,size,c in [(0,ok,teal),(ok,100-ok-unknown,amber)]:
        if size:ring.create_arc(10,10,118,118,start=90-start*3.6,extent=-min(359.99,size*3.6),style='arc',width=10,outline=c)
    ring.create_text(64,55,text=str(ok) if unknown<100 else '—',font=('Segoe UI',26,'bold'),fill=fg)
    ring.create_text(64,84,text='de 100',font=('Segoe UI',10),fill=mut)
    t=box(f,card);t.pack(fill='x',expand=True,anchor='center')
    words(t,'Pontuação de segurança',15,fg,True,space=(0,4))
    words(t,f'{ok} pontos confirmados   •   {100-unknown-ok} a revisar   •   {unknown} sem leitura',10,mut,space=(0,8))
    words(t,('Há configurações para revisar.' if issue else 'Os critérios verificados estão em ordem.' if ok else 'Não foi possível avaliar a proteção.')+(' A avaliação é parcial porque faltam dados do Windows.' if unknown else ''),10,amber if issue else mut)
    a,b=cols(w,2)
    for f,code,name,indices in [(a,0xea18,'Microsoft Defender',[0,1,2]),(b,0xe72e,'Firewall',[3,4,5])]:
        heading(f,code,name,teal)
        for j,i in enumerate(indices):profile_check(f,rows[i],j==0)
    f=single(w);heading(f,0xe7f8,'Acesso ao computador')
    for i,row in enumerate(rows[6:]):profile_check(f,row,i==0)
def firewall_cards(w,rows):
    n=sum(r[1]=='Atendido' for r in rows);missing=sum(r[1]=='Sem leitura' for r in rows)
    top=single(w);heading(top,0xe72e,'Proteção por tipo de rede',teal)
    words(top,f'{n} de 3 perfis com proteção confirmada',16,fg,True)
    mini_bar(top,100*n/3)
    if missing:words(top,'O Windows não forneceu o estado de todos os perfis.',10,mut,space=(7,0))
    for f,r,(name,glyph,desc) in zip(cols(w,3,card,13),rows,[('Domínio',0xe821,'Redes corporativas gerenciadas.'),('Privado',0xe80f,'Redes confiáveis, como a sua casa.'),('Público',0xe701,'Redes compartilhadas e públicas.')]):
        heading(f,glyph,name)
        state=r[1];tag(f,{'Atendido':'Ativado','Revisar':'Desativado','Sem leitura':'Indisponível'}[state],teal if state=='Atendido' else amber if state=='Revisar' else mut).pack(anchor='w',pady=(2,9))
        words(f,desc); 
        if state=='Revisar':words(f,r[3],10,amber,space=(6,0))
    action_button(w,'Abrir Firewall do Windows  ↗',lambda:sp.Popen([str(system/'control.exe'),'firewall.cpl'])).pack(anchor='w')
def record_cards(k,w,rows):
    sig=k=='signatures';mode=modes[k].get();query=searches[k].get().casefold().strip()
    bad=sum(r[2]==('Sem assinatura' if sig else 'Não') for r in rows)
    good=sum(r[2]==('Válida' if sig else 'Sim') for r in rows)
    values=[('Arquivos verificados',len(rows),sky),('Assinaturas válidas',good,teal),('Sem assinatura',bad,amber)] if sig else [('Detecções',len(rows),sky),('Ações bem-sucedidas',good,teal),('Para revisar',bad,amber)]
    for f,(title_,num,c) in zip(cols(w,3,card,12),values):
        ink(f,str(num),19,c,True).pack(anchor='w');words(f,title_,10,mut)
    if sig:words(w,'A ausência de assinatura, por si só, não indica uma ameaça.',10,mut,space=(0,10))
    def fits(row):
        if query not in ' '.join(map(str,row)).casefold():return False
        return mode=='Todas' or (mode=='Outras' and row[2] not in ('Válida','Sem assinatura')) or row[2]=={'Válidas':'Válida','Ação bem-sucedida':'Sim','Revisar':'Não'}.get(mode,mode)
    filtered=[r for r in rows if fits(r)];start=offsets[k]
    if start>=len(filtered):start=offsets[k]=0
    def go(n):
        offsets[k]=n;boards[k][0].yview_moveto(0);build_view(k)
    if len(filtered)>12:
        b=stack(w)
        if start:action_button(b,'‹ Anterior',lambda:go(start-12)).pack(side='left')
        if start+12<len(filtered):action_button(b,'Próximos ›',lambda:go(start+12)).pack(side='right')
        ink(b,f'{start+1} – {min(len(filtered),start+12)} de {len(filtered)}',10,mut).pack(pady=7)
    if not filtered:words(single(w),'Nenhum resultado para este filtro.' if rows else 'Nenhuma detecção registrada.' if not sig else 'Nenhum arquivo disponível para análise.')
    for r in filtered[start:start+12]:
        f=single(w,card,13)
        name=r[0] if sig else r[1];state=r[2] if sig else 'Ação bem-sucedida' if r[2]=='Sim' else 'Revisar'
        color=teal if state in ('Válida','Ação bem-sucedida') else mut if state=='Sem leitura' else amber
        emblem(f,0xe73e if color==teal else 0xe7ba if color==amber else 0xe946,color).pack(side='left',padx=(0,13),anchor='n')
        end=box(f,card);end.pack(side='right',padx=(14,0))
        tag(end,state,color).pack(anchor='e')
        if sig:action_button(end,'Copiar caminho',lambda p=r[3]:copy_text(p)).pack(anchor='e',pady=(6,0))
        center=box(f,card);center.pack(fill='x',expand=True)
        words(center,name,11,fg,True);words(center,('Fabricante  ·  '+r[1]) if sig else r[0]+'   •   ID '+str(r[3]),10,mut,space=(3,0))
        if sig:words(center,r[3],9,mut,space=(3,0))
def registry_value(key,name):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key) as h:return str(winreg.QueryValueEx(h,name)[0]).strip()
    except OSError:return ''
def pc_info(w,rows):
    groups_={}
    for category_,name,info in rows:groups_.setdefault(category_,[]).append((name,info))
    bios=r'HARDWARE\DESCRIPTION\System\BIOS'
    model=' '.join([registry_value(bios,'SystemManufacturer'),registry_value(bios,'SystemProductName')]).strip()
    cpu=registry_value(r'HARDWARE\DESCRIPTION\System\CentralProcessor\0','ProcessorNameString') or platform.processor()
    win=r'SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    osname='Windows '+('11' if sys.getwindowsversion().build>=22000 else '10')+' '+registry_value(win,'DisplayVersion')
    top=single(w,accent)
    graphic=tk.Canvas(top,width=94,height=78,bg=accent,highlightthickness=0);graphic.pack(side='left',padx=(0,18))
    graphic.create_rectangle(8,9,86,59,width=3,outline=sky,fill=card)
    graphic.create_line(47,59,47,69,30,69,65,69,width=3,fill=sky)
    graphic.create_line(20,36,33,36,39,23,48,48,54,32,63,36,75,36,width=2,fill=teal)
    group=box(top,accent);group.pack(fill='x',expand=True)
    words(group,platform.node(),17,fg,True)
    words(group,model or 'Computador Windows',11,fg,space=(2,3))
    words(group,osname+'    •    '+platform.machine()+'    •    Ligado há '+duration(kernel.GetTickCount64()//1000))
    mem,_,disk=vitals()
    slots=cols(w,2)
    for f,(title_,code,val,detail,rate) in zip(slots,[('Memória RAM',0xe950,fmt(mem[1]/2**30)+' GiB' if mem else '—',fmt(mem[0]/2**30)+' GiB em uso' if mem else 'Sem leitura',100*mem[0]/mem[1] if mem else 0),('Unidade '+system.drive,0xeda2,fmt(disk.total/2**30,0)+' GiB' if disk else '—',fmt(disk.free/2**30)+' GiB livres' if disk else 'Sem leitura',100*disk.used/disk.total if disk else 0)]):
        heading(f,code,title_);words(f,val,17,fg,True);mini_bar(f,rate,amber if rate>90 else teal);words(f,detail)
    strip(w,'Componentes')
    groups_.setdefault('CPU',[(cpu,str(os.cpu_count())+' processadores lógicos')])
    groups_.setdefault('Placa-mãe',[(registry_value(bios,'BaseBoardManufacturer'),registry_value(bios,'BaseBoardProduct'))])
    groups_.setdefault('BIOS',[(registry_value(bios,'BIOSVendor'),registry_value(bios,'BIOSVersion'))])
    groups_['Windows']=[(osname,'Compilação '+platform.version())]
    if current and not groups_.get('Adaptador'):groups_['Adaptador']=[(current['name'],current['ip'] or 'IPv6')]
    blocks=[('CPU',0xe9d9),('GPU',0xe7f4),('Placa-mãe',0xe950),('BIOS',0xe713),('Memória',0xe950),('Disco',0xeda2),('Windows',0xe7f8),('Adaptador',0xe701)]
    blocks=[(name,g) for name,g in blocks if groups_.get(name) and any(a or b for a,b in groups_[name])]
    for i in range(0,len(blocks),2):
        for f,(name,glyph) in zip(cols(w,min(2,len(blocks)-i)),blocks[i:i+2]):
            heading(f,glyph,{'CPU':'Processador','GPU':'Placa de vídeo','Adaptador':'Rede','Memória':'Módulos de memória'}.get(name,name))
            for j,(a,b) in enumerate(groups_[name]):
                if j:divider(f)
                words(f,a or b,11,fg,True)
                if a and b:words(f,'Driver '+b if name=='GPU' else b,10,mut,space=(2,0))
    strip(w,'Sensores e bateria')
    missing=[]
    for key in ('Temperatura CPU','Temperatura GPU','Bateria','Saúde da bateria','SMART','Sensor do disco','Desgaste do disco'):
        vals=groups_.get(key,[])
        if not vals:continue
        if vals[0][0]=='Sem leitura':missing.append(key);continue
        f=single(w);heading(f,0xe95e,key)
        for a,b in vals:words(f,a+'   •   '+b,10,amber if b=='Falha prevista' else fg,space=(1,3))
    if missing:words(single(w),'Leituras indisponíveis  •  '+'   ·   '.join(missing))
def drives(w,rows):
    for drive,total,used,free,pct in rows:
        f=single(w);heading(f,0xeda2,'Unidade '+drive,sky,fmt(pct)+'% em uso',amber if pct>=90 else teal)
        words(f,fmt(free)+' GiB livres',17,fg,True);mini_bar(f,pct,amber if pct>=90 else teal)
        words(f,fmt(used)+' GiB usados de '+fmt(total)+' GiB',10,mut)
def build_view(k):
    draw_jobs.pop(k,None)
    if k not in boards:return
    c,w=boards[k]
    for node in w.winfo_children():node.destroy()
    if k not in data:words(single(w),'Consultando o Windows…');return
    rows=data[k]
    if rows is None:
        f=single(w);heading(f,0xe946,'Leitura indisponível',amber)
        words(f,'O Windows não retornou o histórico do Defender. Confira as permissões ou abra a Segurança do Windows.' if k=='threats' else 'Confira as permissões do Windows e tente novamente.')
        return
    if k=='security':overview(w,rows)
    elif k=='firewall':firewall_cards(w,rows)
    elif k in ('signatures','threats'):record_cards(k,w,rows)
    elif k=='health':pc_info(w,rows)
    else:drives(w,rows)

def page(k,cols,hint,actions=()):
    if k in views:
        split_view(k)
        return
    bannertexts[k]=label(pages[k],'',11,sky,True);bannertexts[k].pack(fill='x',pady=(0,8))
    table(k,cols,hint)
    for name,fn in actions:button(bars[k],name,fn).pack(side='right',padx=2)
def status(k,msg):
    if k in views:
        if k in ('security','firewall') and not msg.startswith('Verificando'):msg='Atualizado às '+time.strftime('%H:%M:%S')
        elif msg.startswith('Não foi'):msg='Dados indisponíveis'
        bannertexts[k].config(text=msg)
    else:bannertexts[k].config(text=msg,wraplength=max(620,pages[k].winfo_width()-12))
def load_page(k):
    if k in loaders:loaders[k]()
def reload_current():
    refresh.set()
    if current_page=='updates':start_store()
    else:load_page(current_page)
def fetch(k,fn,done=None):
    if k in busy:return
    status(k,'Consultando o Windows…')
    def finish(rows):
        if done:done(rows)
        else:fill(k,rows);status(k,'Atualizado às '+time.strftime('%H:%M:%S'))
    def error(reason):
        fill(k,None);status(k,'Não foi possível obter os dados. Verifique as permissões ou a disponibilidade do recurso.')
    job(k,fn,finish,error)
def script(code,seconds=50):
    proc=sp.run([str(system/'WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile','-NonInteractive','-Command',"[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ProgressPreference='SilentlyContinue';"+code],creationflags=sp.CREATE_NO_WINDOW,stdout=sp.PIPE,stderr=sp.PIPE,timeout=seconds)
    if proc.returncode or not proc.stdout.strip():raise ValueError(proc.stderr.decode('utf8','replace')[:220] or 'Sem leitura')
    return json.loads(proc.stdout.decode('utf-8-sig'))
def psrows(code):
    return script("$ErrorActionPreference='Stop';$a=@(&{"+code+"});[pscustomobject]@{rows=$a}|ConvertTo-Json -Compress -Depth 5")['rows']
def settings_uri(uri):os.startfile('ms-settings:'+uri)
def safe_url(url):webbrowser.open(url)
def readings(sql,*args):return list(db.execute(sql,args))
def severity(v):return 'Crítico' if v>=98 else 'Atenção'
lastalert={};lastsample=0;lastbytes=[0,0];lastsecurity={};limits=Counter()
def record_sample():
    global lastsample,lastbytes
    if now()-lastsample<5:return
    values=[v[0] for v in resources];delta=[max(0,a-b) for a,b in zip(totals,lastbytes)];lastbytes=list(totals)
    db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?)',(now(),*values,*delta));db.commit();lastsample=now()
    for key,title_,v in zip(('cpu','ram','disk'),('CPU','RAM','Disco'),values):
        limits[key]=limits[key]+1 if v is not None and v>=cfg[key] else 0
        if limits[key]>=3 and now()-lastalert.get(key,0)>900:
            lastalert[key]=now();alert(severity(v),f'{title_} em {v:.0f}% por três leituras. Confira o desempenho.')
    if current_page=='perf':performance()
    if now()-lastplot>60:history_plot()
def graph(k):
    cv=tk.Canvas(pages[k],height=108,bg=card,bd=0,highlightthickness=0)
    cv.pack(fill='x',pady=(0,10));return cv
def plot(cv,series,cap,legend):
    cv.delete('all');w=max(cv.winfo_width(),600)-20
    cv.create_text(12,13,text=legend,fill=mut,anchor='w',font=('Segoe UI',9,'bold'))
    for y in (32,62,92):cv.create_line(16,y,w,y,fill=line)
    for arr,c in series:
        prev=None
        for i,v in enumerate(arr):
            x=16+i*(w-16)/max(1,len(arr)-1)
            if v is None:
                if cv==latgraph:cv.create_text(x,83,text='×',fill=amber)
                prev=None;continue
            y=92-60*min(1,v/max(cap,1))
            if prev:cv.create_line(*prev,x,y,fill=c,width=2)
            cv.create_oval(x-2,y-2,x+2,y+2,outline=c,fill=c);prev=x,y
perfgraph=graph('perf');latgraph=graph('stability')
def performance():
    rows=readings('SELECT t,cpu,ram,disk,rx,tx FROM samples ORDER BY t DESC LIMIT 500')
    fill('perf',[(stamp(t),*[round(v,1) if v is not None else '—' for v in (c,r,d)],volume(rx),volume(tx)) for t,c,r,d,rx,tx in rows])
    hot=[a for a,k in zip(('CPU','Memória','Disco'),('cpu','ram','disk')) if limits[k]>=3]
    status('perf','Uso elevado persistente • '+', '.join(hot) if hot else 'Nenhum limite excedido por três coletas consecutivas')
    plot(perfgraph,[([r[j] for r in rows[:90][::-1]],c) for j,c in enumerate((teal,sky,purple),1)],100,'CPU em verde    /    RAM em azul    /    Disco ocupado em violeta     •     0 a 100%')
page('perf',[('Coleta',165),('CPU %',90),('RAM %',90),('Disco %',95),('Recebido',110),('Enviado',110)],'Tráfego do adaptador entre coletas. Para investigar gargalos, ordene os processos por uso de CPU ou RAM.',[('Processos',lambda:show('proc'))])
loaders['perf']=performance
perfgraph.bind('<Configure>',lambda e:performance())
def notifications():
    rows=readings('SELECT * FROM alerts ORDER BY rowid DESC LIMIT 500')
    fill('alerts',[(level,stamp(t),msg) for t,level,msg in rows]);status('alerts',f'{len(rows)} alertas registrados')
page('alerts',[('Gravidade',145),('Data',170),('Mensagem',520)],'Alertas de uso elevado, rede e mudanças de segurança. Os avisos nativos seguem as preferências do Windows.',[('Limites',lambda:show('settings'))])
loaders['alerts']=notifications
def security_scan():
    return script("""$ErrorActionPreference='Stop';$r=@{}
try{$m=Get-MpComputerStatus;$r.av=$m.AntivirusEnabled;$r.rt=$m.RealTimeProtectionEnabled;$r.sig=($m.AntivirusSignatureAge -le 2)}catch{}
try{Get-NetFirewallProfile -PolicyStore ActiveStore|ForEach-Object {$r[$_.Name]=($_.Enabled -eq 'True')}}catch{}
try{$r.rdp=((Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Terminal Server').fDenyTSConnections -eq 1)}catch{}
try{$r.smb=(!(Get-SmbServerConfiguration).EnableSMB1Protocol)}catch{}
$r|ConvertTo-Json -Compress""")
checks=[('av','Defender ativo',15,'Confira o antivírus em uso.'),('rt','Proteção em tempo real',20,'Revise a proteção em tempo real.'),('sig','Definições de até 2 dias',15,'Atualize as definições do Defender.'),('Domain','Firewall de domínio',10,'Revise o perfil de domínio.'),('Private','Firewall privado',10,'Ative o firewall privado.'),('Public','Firewall público',10,'Ative o firewall público.'),('rdp','Área de Trabalho Remota desativada',10,'Desative o acesso remoto se dispensável.'),('smb','SMBv1 do servidor desativado',10,'Revise o uso de SMBv1.')]
def security_result(raw):
    score=coverage=0;rows=[]
    for key,name,weight,tip in checks:
        v=raw.get(key)
        if type(v)==bool:
            coverage+=weight;score+=weight if v else 0
            if key in lastsecurity and lastsecurity[key]!=v:
                msg=name+' • '+('Critério atendido' if v else 'Revisar')
                alert('Informação' if v else 'Atenção',msg);audit(msg)
            lastsecurity[key]=v
        else:v=None
        rows.append((name,'Sem leitura' if v is None else 'Atendido' if v else 'Revisar',weight,'Verifique as permissões.' if v is None else '—' if v else tip))
    fill('security',rows);status('security',f'{score}/100 pontos confirmados    •    {100-coverage} pontos sem leitura')
    fill('firewall',[r for r in rows if r[0].startswith('Firewall')]);status('firewall','Perfis efetivos do Firewall do Windows')
    (base/'Seguranca.json').write_text(json.dumps(lastsecurity),encoding='utf8')
def security_refresh():
    if not data.get('security'):status('security','Verificando a proteção…');status('firewall','Verificando os perfis…')
    job('security',security_scan,security_result,lambda _:security_result({}))
for k in ('security','firewall'):
    page(k,[('Critério',275),('Resultado',120),('Peso',75),('Recomendação',330)],'A soma considera apenas critérios confirmados. Sem leitura indica incerteza. Outros antivírus podem substituir o Defender.',[('Segurança do Windows',lambda:os.startfile('windowsdefender:'))])
    loaders[k]=security_refresh
page('threats',[('Detecção',175),('Ameaça',240),('Ação bem-sucedida',160),('ID',130)],'Histórico mantido pelo Microsoft Defender.',[('Abrir Defender',lambda:os.startfile('windowsdefender:'))])
def threats():
    return [(r['t'],r['n'] or 'Sem nome','Sim' if r['ok'] else 'Não',r['id']) for r in psrows("""$names=@{};Get-MpThreat|ForEach-Object {$names[$_.ThreatID]=$_.ThreatName};Get-MpThreatDetection|Sort-Object InitialDetectionTime -Descending|ForEach-Object {[pscustomobject]@{t=$_.InitialDetectionTime.ToString('yyyy-MM-dd HH:mm');n=$names[$_.ThreatID];ok=$_.ActionSuccess;id=$_.ThreatID}}""")]
loaders['threats']=lambda:fetch('threats',threats)
def audit_paths(files):
    result={}
    for i in range(0,len(files),40):
        block=files[i:i+40]
        if not block:continue
        code='@('+','.join(quote(f) for f in block)+')|ForEach-Object {$f=$_;$s=$null;$v=$null;try{$v=(Get-Item -LiteralPath $f).VersionInfo.CompanyName;$s=Get-AuthenticodeSignature -LiteralPath $f}catch{};[pscustomobject]@{file=$f;publisher=$v;state=[string]$s.Status}}'
        for item in attempt(psrows,code) or []:
            result[item['file']]=(item['publisher'] or '—',{'Valid':'Válida','NotSigned':'Sem assinatura','HashMismatch':'Hash divergente','NotTrusted':'Não confiável'}.get(item['state'],item['state'] or 'Sem leitura'))
    return result
def localfile(p):
    return bool(p and re.match(r'^[A-Za-z]:\\',p) and kernel.GetDriveTypeW(p[:3])==3 and os.path.isfile(p))
def signatures():
    paths=set(icon_files().values())
    for r in attempt(psrows,"Get-Process | Where-Object Path | Select-Object Path -Unique") or []:paths.add(r['Path'])
    paths=sorted(p for p in paths if localfile(p) and p.lower().endswith('.exe'))
    info=audit_paths(paths)
    return [(Path(p).name,*info.get(p,('—','Sem leitura')),p) for p in paths]
page('signatures',[('Arquivo',175),('Fabricante',180),('Assinatura',170),('Localização',420)],'Executáveis locais identificados em processos e ícones de instalação. A ausência de assinatura, isoladamente, não comprova risco.',[('Sem assinatura',lambda:filters['signatures'].set('Sem assinatura'))])
loaders['signatures']=lambda:fetch('signatures',signatures)
runkey=r'Software\Microsoft\Windows\CurrentVersion\Run'
disabledkey=r'Software\Vigia\Inicializacao'
def regvalues(hive,key):
    try:
        with winreg.OpenKey(hive,key) as h:return {n:(v,t) for n,v,t in [winreg.EnumValue(h,i) for i in range(winreg.QueryInfoKey(h)[1])] if t in (1,2)}
    except OSError:return {}
def startitems():
    groups=[];paths=[]
    for hive,path,scope,state in [(winreg.HKEY_CURRENT_USER,runkey,'Usuário','Ativo'),(winreg.HKEY_CURRENT_USER,disabledkey,'Usuário','Pausado'),(winreg.HKEY_LOCAL_MACHINE,runkey,'Computador','Registrado')]:
        for name,(cmd,typ) in regvalues(hive,path).items():
            m=re.match(r'\s*"?(.+?\.exe)(?:"|\s|$)',os.path.expandvars(cmd),re.I)
            p=m[1] if m else ''
            if localfile(p):paths.append(p)
            groups.append((name,state,scope,p,cmd))
    for folder in (Path(os.environ['APPDATA']),Path(os.environ['ProgramData'])):
        for f in (folder/'Microsoft/Windows/Start Menu/Programs/Startup').glob('*'):
            if f.suffix.lower() in ('.lnk','.exe','.bat','.cmd'):groups.append((f.name,'Registrado','Pasta','',str(f)))
    info=audit_paths(list(set(paths)))
    return [(n,s,h,*info.get(p,('—','Sem leitura')),'Opcional se não usa' if Path(p).stem.lower() in apps else 'Revisar',p or cmd,cmd) for n,s,h,p,cmd in groups]
def toggle_start(enable):
    r=pick('startup')
    if not r:return
    if r[2]!='Usuário' or r[1]!=('Pausado' if enable else 'Ativo'):return messagebox.showinfo('Inicialização','Selecione uma entrada compatível do usuário. Para outros itens use as configurações do Windows.')
    a,b=(disabledkey,runkey) if enable else (runkey,disabledkey)
    n=r[0];entry=regvalues(winreg.HKEY_CURRENT_USER,a).get(n)
    if not entry or entry[0]!=r[-1] or n.lower() in [v.lower() for v in regvalues(winreg.HKEY_CURRENT_USER,b)]:return messagebox.showwarning('Vigia','Entrada alterada ou já existente. Atualize a lista.')
    if not enable and re.search(r'(?i)(defender|securityhealth|antivirus|endpoint protection|crowdstrike|sentinelone|sophos|kaspersky|bitdefender|malwarebytes|eset)',n+' '+entry[0]):return messagebox.showinfo('Vigia','Entrada de proteção preservada.')
    if not messagebox.askyesno('Inicialização',('Restaurar' if enable else 'Desabilitar')+' '+n+' no próximo login?\n'+entry[0],default='no'):return
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,b,0,winreg.KEY_WRITE) as dest:winreg.SetValueEx(dest,n,0,entry[1],entry[0])
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,a,0,winreg.KEY_SET_VALUE) as src:winreg.DeleteValue(src,n)
        audit('Inicialização • '+n+(' restaurado' if enable else ' pausado'));load_page('startup')
    except OSError as e:messagebox.showerror('Inicialização',str(e))
page('startup',[('Nome',180),('Entrada',110),('Escopo',120),('Fabricante',170),('Assinatura',145),('Sugestão',160),('Localização',400),('Comando',550)],'Entradas Run e pastas de inicialização. Pausar guarda a entrada do usuário. Restaurar recupera o comando original. O Windows pode aplicar outras restrições.',[('Windows',lambda:settings_uri('startupapps')),('Restaurar',lambda:toggle_start(True)),('Pausar',lambda:toggle_start(False))])
loaders['startup']=lambda:fetch('startup',startitems)
def health():
    result=[('Sistema',platform.node(),platform.platform()),('Processador',platform.processor(),str(os.cpu_count())+' processadores lógicos')]
    raw=attempt(psrows,r"""
$ErrorActionPreference='SilentlyContinue'
function item($a,$b,$c){[pscustomobject]@{a=$a;b=[string]$b;c=[string]$c}}
Get-CimInstance Win32_ComputerSystem|ForEach-Object {item 'Modelo' $_.Manufacturer $_.Model}
Get-CimInstance Win32_Processor|ForEach-Object {item 'CPU' $_.Name ("$($_.NumberOfCores) núcleos / $($_.MaxClockSpeed) MHz")}
Get-CimInstance Win32_BaseBoard|ForEach-Object {item 'Placa-mãe' $_.Manufacturer $_.Product}
Get-CimInstance Win32_BIOS|ForEach-Object {item 'BIOS' $_.Manufacturer $_.SMBIOSBIOSVersion}
Get-CimInstance Win32_PhysicalMemory|ForEach-Object {item 'Memória' $_.Manufacturer ("$($_.Capacity/1GB) GiB / $($_.Speed) MT/s")}
Get-CimInstance Win32_VideoController|ForEach-Object {item 'GPU' $_.Name $_.DriverVersion}
Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter=True'|ForEach-Object {item 'Adaptador' $_.Name $_.NetConnectionID}
Get-PhysicalDisk|ForEach-Object {$x=Get-StorageReliabilityCounter -PhysicalDisk $_;item 'Disco' $_.FriendlyName ("$($_.MediaType) / $([math]::Round($_.Size/1GB)) GiB / $($_.HealthStatus)");if($x.Temperature){item 'Sensor do disco' $_.FriendlyName "$($x.Temperature) °C"};if($null -ne $x.Wear){item 'Desgaste do disco' $_.FriendlyName "$($x.Wear)%"}}
Get-CimInstance -Namespace root/wmi MSStorageDriver_FailurePredictStatus|ForEach-Object {item 'SMART' $_.InstanceName $(if($_.PredictFailure){'Falha prevista'}else{'Sem previsão de falha'})}
foreach($ns in 'root/LibreHardwareMonitor','root/OpenHardwareMonitor'){Get-CimInstance -Namespace $ns Sensor | Where-Object {$_.SensorType -eq 'Temperature' -and $_.Identifier -match 'cpu|gpu'}|ForEach-Object {item $(if($_.Identifier -match 'gpu'){'Temperatura GPU'}else{'Temperatura CPU'}) $_.Name "$($_.Value) °C"}}
Get-CimInstance Win32_Battery|ForEach-Object {item 'Bateria' $_.Name "$($_.EstimatedChargeRemaining)% de carga"}
Get-CimInstance -Namespace root/wmi BatteryStaticData|ForEach-Object {$id=$_.InstanceName;$cap=$_.DesignedCapacity;$actual=(Get-CimInstance -Namespace root/wmi BatteryFullChargedCapacity|Where-Object InstanceName -eq $id).FullChargedCapacity;if($cap -gt 0 -and $actual -gt 0){$pc=[math]::Min(100.0,[math]::Round($actual*100/$cap,1));item 'Saúde da bateria' "$actual / $cap mWh" "$pc% de saúde / $(100-$pc)% de desgaste"}}
""") or []
    result.extend((r['a'],r['b'],r['c']) for r in raw)
    for name in ['SMART','Temperatura CPU','Temperatura GPU','Saúde da bateria']:
        if not any(r[0]==name for r in result):result.append((name,'Sem leitura','Sensor, provedor ou permissão indisponível'))
    return result
page('health',[('Componente',195),('Identificação',320),('Informação',370)],'Temperaturas de CPU e GPU usam sensores WMI do LibreHardwareMonitor ou OpenHardwareMonitor quando disponíveis. SMART depende do controlador.')
loaders['health']=lambda:fetch('health',health)
def volumes():
    rows=[]
    for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
        drive=c+':'+os.sep
        if kernel.GetDriveTypeW(drive)==3:
            u=attempt(shutil.disk_usage,drive)
            if u:rows.append((drive,round(u.total/2**30,1),round(u.used/2**30,1),round(u.free/2**30,1),round(100*u.used/u.total,1)))
    return rows
page('storage',[('Unidade',145),('Total GiB',130),('Usado GiB',130),('Livre GiB',130),('Ocupado %',120)],'Unidades fixas acessíveis nesta conta.',[('Analisar arquivos',lambda:show('clean'))])
loaders['storage']=lambda:fetch('storage',volumes)
import uuid,stat
from dataclasses import dataclass
@dataclass(frozen=True)
class Candidate:
    size:int
    modified:int
    identity:tuple
    group:str
    root:Path
    original:str=''
    digest:str=''
    def matches(self,st):
        return (st.st_dev,st.st_ino,st.st_ctime_ns)==self.identity and st.st_mtime_ns==self.modified and st.st_size==self.size
candidates={};marks=set();trashbytes=None;scanstop=threading.Event()
clean_mode='';clean_status='';cleanbuttons=[];clean_seen=0
def trash_info():
    class Bin(ct.Structure):
        _fields_=[('cb',ct.c_ulong),('size',ct.c_longlong),('n',ct.c_longlong)]
    info=Bin();info.cb=ct.sizeof(info)
    if ct.windll.shell32.SHQueryRecycleBinW(None,ct.byref(info))==0:return info.n,info.size
def pretty_size(n):
    if n is None:return '—'
    for unit in ('B','KB','MB','GB','TB'):
        if n<1024 or unit=='TB':return (str(int(n)) if unit=='B' else fmt(n,1))+' '+unit
        n/=1024
def sources():
    local=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData/Local')))
    roots=[(Path(tempfile.gettempdir()),'Temporários'),(local/'Temp','Temporários'),(system.parent/'Temp','Temp do Windows'),(local/'CrashDumps','Relatórios de falhas'),(local/'D3DSCache','Cache gráfico')]
    for vendor in ('Google/Chrome/User Data','Microsoft/Edge/User Data','BraveSoftware/Brave-Browser/User Data','Mozilla/Firefox/Profiles'):
        directory=local/vendor
        for profile in attempt(lambda:list(directory.iterdir())) or []:
            if 'Mozilla' in vendor:roots.append((profile/'cache2/entries','Cache do navegador'))
            elif profile.name=='Default' or profile.name.startswith('Profile '):
                for sub in ('Cache/Cache_Data','Code Cache/js','Code Cache/wasm','GPUCache'):
                    roots.append((profile/sub,'Cache do navegador'))
    return list(dict.fromkeys(roots))
def private_area(p):
    return any(p==q or q in p.parents for q in (base,system.parent/'System32',system.parent/'WinSxS',Path(os.environ.get('ProgramData','C:/ProgramData'))))
def fixed_folder(folder):
    p=Path(os.path.abspath(folder))
    if p==Path(p.anchor) or not re.fullmatch('[A-Za-z]:',p.drive) or kernel.GetDriveTypeW(p.anchor)!=3:return False
    try:
        if p.resolve(strict=True)!=p or not p.is_dir() or private_area(p):return False
        for x in [p,*p.parents]:
            if x.lstat().st_file_attributes&0x400:return False
        return True
    except (OSError,RuntimeError):return False
def clean_stat(p):
    try:
        st=p.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or not st.st_size or st.st_file_attributes&(0x400|0x1000|0x40000|0x400000|7):return None
        return st
    except OSError:return None
def digest_file(p,cancel=None):
    sha=hashlib.sha256()
    with p.open('rb') as f:
        while True:
            if halt.is_set() or cancel and cancel.is_set():raise InterruptedError()
            chunk=f.read(1024*1024)
            if not chunk:break
            sha.update(chunk)
    return sha.hexdigest()
def scan_sources(roots,personal=False,days=7,cancel=None,progress=None):
    grouped={};result={};seen_count=skips=visited=0;last=0;started=time.time()
    done=0;total_units=len(roots) if not personal else 0
    def check(stage):
        nonlocal last
        if halt.is_set() or cancel and cancel.is_set():raise InterruptedError()
        if progress and (time.monotonic()-last>.15 or stage=='Concluindo'):
            last=time.monotonic();progress(stage,seen_count,done,total_units)
    def skip(exc):
        nonlocal skips
        skips+=1
    for done,(folder,group) in enumerate(roots):
        check(group)
        if not fixed_folder(folder):
            if folder.exists():skips+=1
            continue
        if not personal and group=='Temporários' and folder.name.lower() not in ('temp','tmp','temporarios','temporários'):continue
        visited+=1
        for dirname,dirs,files in os.walk(folder,onerror=skip,followlinks=False):
            check(group);parent=Path(dirname);valid=[]
            for d in dirs:
                sub=parent/d
                if d.lower() in ('windows','program files','program files (x86)','appdata','programdata','system volume information','node_modules','venv') or d.startswith(('.','$','_MEI')) or private_area(sub):continue
                try:
                    if not sub.lstat().st_file_attributes&(0x400|0x1000|0x40000|0x400000|6):valid.append(d)
                except OSError:skips+=1
            dirs[:]=valid
            for name in files:
                seen_count+=1
                if seen_count%100==0:check(group)
                f=parent/name
                if name.startswith(('.','~$')) or f.suffix.lower() in ('.sys','.dll','.exe','.msi','.lnk','.bat','.cmd','.ps1','.com','.reg','.vbs','.scr','.msix','.drv','.ocx','.key','.pem','.pfx','.kdbx','.sqlite','.db','.crdownload','.part','.partial'):continue
                st=clean_stat(f)
                if not st:continue
                age=(started-st.st_mtime)/86400
                if not personal and age<days:continue
                if not personal and group=='Relatórios de falhas' and f.suffix.lower() not in ('.dmp','.mdmp','.wer','.hdmp'):continue
                if not personal and group in ('Temporários','Temp do Windows') and f.suffix.lower() not in ('.tmp','.temp','.log','.old','.etl','.dmp','.bak.tmp','.cache','.chk','.trace','.mdmp','.hdmp','.tmp1','.tmp2','.wer','.blg','.dmp.tmp','.err','.out.tmp'):continue
                category=group if not personal else ('Grandes e antigos' if age>=180 else 'Grandes') if st.st_size>=100*2**20 else 'Antigos' if age>=180 else ''
                rec=Candidate(st.st_size,st.st_mtime_ns,(st.st_dev,st.st_ino,st.st_ctime_ns),category,folder)
                if category:result[str(f)]=rec
                if personal:grouped.setdefault(st.st_size,[]).append((f,rec))
    if personal:
        done=0;total_units=sum(len(items) for items in grouped.values() if len(items)>1);last=0
    for size,items in grouped.items():
        if len(items)<2:continue
        seen={}
        for f,rec in sorted(items,key=lambda item:(item[1].modified,str(item[0]))):
            check('Comparando duplicatas');done+=1
            try:
                if not valid_record(f,rec):continue
                sig=digest_file(f,cancel)
            except InterruptedError:raise
            except OSError:skips+=1;continue
            if sig in seen:
                result[str(f)]=Candidate(rec.size,rec.modified,rec.identity,'Duplicatas',rec.root,seen[sig],sig)
                result.pop(seen[sig],None)
            else:seen[sig]=str(f)
    if personal:done=total_units
    check('Concluindo')
    return result,seen_count,skips,visited
def valid_record(f,rec):
    try:
        st=clean_stat(f)
        return bool(st and rec.matches(st) and f.is_relative_to(rec.root) and not private_area(f) and f.resolve(strict=True)==f and fixed_folder(f.parent))
    except (OSError,RuntimeError):return False
def ready_for_delete(path,rec,selection):
    f=Path(path)
    if not valid_record(f,rec):return False
    if rec.original:
        ref=Path(rec.original)
        if rec.original in selection or not ref.is_relative_to(rec.root) or not clean_stat(ref) or ref.resolve(strict=True)!=ref or not fixed_folder(ref.parent):return False
        if digest_file(ref)!=rec.digest or digest_file(f)!=rec.digest:return False
    return valid_record(f,rec)
def delete_checked(path,rec,selection):
    import msvcrt
    if not ready_for_delete(path,rec,selection):return False
    api=ct.WinDLL('kernel32',use_last_error=True)
    create=api.CreateFileW
    create.restype=wt.HANDLE
    create.argtypes=[wt.LPCWSTR,wt.DWORD,wt.DWORD,ct.c_void_p,wt.DWORD,wt.DWORD,wt.HANDLE]
    handle=create(path,0x80010000,1,None,3,0x00200000,None)
    if handle==ct.c_void_p(-1).value:raise ct.WinError(ct.get_last_error())
    try:fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
    except Exception:
        api.CloseHandle(wt.HANDLE(handle));raise
    try:
        st=os.fstat(fd)
        if (st.st_dev,st.st_ino)!=rec.identity[:2] or not st.st_ino or st.st_nlink!=1 or st.st_size!=rec.size or st.st_mtime_ns!=rec.modified:return False
        if not valid_record(Path(path),rec):return False
        flag=wt.BOOL(True)
        if not api.SetFileInformationByHandle(wt.HANDLE(handle),4,ct.byref(flag),ct.sizeof(flag)):raise ct.WinError(ct.get_last_error())
    finally:os.close(fd)
    return True
def delete_batch(selection,progress=None):
    deleted=[];errors=[];last=0
    for i,(p,rec) in enumerate(selection.items(),1):
        try:
            if delete_checked(p,rec,selection):deleted.append(p)
        except (OSError,RuntimeError) as exc:
            msg=str(exc)[:160]
            if len(errors)<3 and msg not in errors:errors.append(msg)
        if progress and (time.monotonic()-last>.08 or i==len(selection)):
            last=time.monotonic();progress(i,len(selection))
    return deleted,errors
def cleaning():return bool({'clean','delete_files','empty_bin'}&busy)
def clean_controls():
    for b in cleanbuttons:b.configure(state='disabled' if cleaning() else 'normal')
    remove_btn.configure(state='normal' if marks and not cleaning() else 'disabled')
    cancel_btn.configure(state='normal' if 'clean' in busy else 'disabled')
    age_box.configure(state='disabled' if cleaning() else 'readonly')
def clean_summary():
    total=sum(candidates[p].size for p in marks)
    hidden=len(marks.difference(r[-1] for r in tables['clean'].rows)) if marks else 0
    chosen.config(text=f'{len(marks)} selecionados  •  {pretty_size(total)}'+(f'  •  {hidden} fora do filtro' if hidden else ''))
    clean_controls()
def clean_list(reset=False):
    if reset:
        groups={}
        for rec in candidates.values():
            n,b=groups.get(rec.group,(0,0));groups[rec.group]=(n+1,b+rec.size)
        for g,lbl in scan_totals.items():
            lbl.config(text=pretty_size(groups[g][1]) if g in groups else '—')
        categories[:]=['Todas as categorias']+sorted(groups)
        group_box.config(values=[categories[0]]+[f'{g}  ·  {groups[g][0]}  ·  {pretty_size(groups[g][1])}' for g in categories[1:]])
        group_box.current(0);filters['clean'].set('')
        tables['clean'].top=0
    g=categories[group_box.current()]
    fill('clean',[('Sim' if p in marks else 'Não',Path(p).name,r.size,r.group,stamp(r.modified/1e9),r.original or '—',p) for p,r in candidates.items() if g==categories[0] or g==r.group])
    clean_summary()
def meter(value=0,caption=None):
    clean_bar.stop()
    if value is None:
        clean_bar.config(mode='indeterminate',value=0)
        if cfg['motion']:clean_bar.start(25)
    else:clean_bar.config(mode='determinate',value=value)
    caption=caption or f'{int(value)}%'
    clean_pct.config(text=caption,fg=teal if value is not None else sky)
    active=value is None or (value<100 and caption.endswith('%'))
    buttons['clean'].config(text='   Limpeza'+('   '+(caption if value is not None else '…') if active else ''))
    root.title(('Limpeza '+caption+'   •   ' if active else '')+'Vigia  •  Monitor do sistema')
def clean_progress(msg,value=None):
    def update(_):
        scan_note.config(text=msg,fg=sky)
        if value is not None:meter(value)
    extraq.put(('clean_note',update,None,False))
def scan_progress(stage,seen,done,total):
    if not total:return clean_progress(f'{stage}   •   {seen} arquivos examinados')
    unit='arquivos comparados' if stage=='Comparando duplicatas' else 'pastas verificadas'
    clean_progress(f'{stage}   •   {done}/{total} {unit}   •   {seen} arquivos examinados',min(99,done*100//total))
def clean_fail(msg):
    meter(0,'Interrompida')
    scan_note.config(text='Operação interrompida. Analise novamente.',fg=amber);clean_controls()
    messagebox.showwarning('Limpeza',msg)
def analyze(temp=True):
    global scanstop
    if cleaning():return
    days=int(age_box.get().split()[0])
    enabled={g for g,var in scan_options.items() if var.get()}
    if temp and not enabled:
        messagebox.showinfo('Limpeza','Marque pelo menos uma categoria para analisar.');return
    if not temp:
        name=filedialog.askdirectory(title='Revisar arquivos grandes, antigos e duplicados',mustexist=True)
        if not name:return
        folder=Path(name)
        protected=[system.parent,Path.home()/'AppData']+[Path(os.environ[k]) for k in ('ProgramFiles','ProgramFiles(x86)','ProgramW6432') if k in os.environ]
        if not fixed_folder(folder) or any(folder.is_relative_to(q) for q in protected):
            messagebox.showwarning('Limpeza','Escolha uma pasta pessoal em um disco local, como Downloads ou Documentos.');return
    if marks and not messagebox.askyesno('Nova análise','Ao concluir, a nova análise substituirá a seleção atual. Continuar?'):return
    scanstop=threading.Event()
    def run_scan():
        try:return scan_sources([(p,g) for p,g in sources() if g in enabled] if temp else [(folder,'Arquivos pessoais')],not temp,days,scanstop,scan_progress)
        except InterruptedError:return None
    def finish(result):
        global candidates,clean_mode
        if result is None or scanstop.is_set():
            meter(0,'Cancelada');scan_note.config(text='Análise cancelada. Resultados anteriores mantidos.');clean_controls();return
        candidates,count,skips,visited=result;marks.clear();meter(100) if visited else meter(0,"Indisponível")
        last_groups.clear()
        if temp:last_groups.update(enabled)
        total=sum(r.size for r in candidates.values())
        clean_mode=f'Temporários e caches • {days} d ou mais' if temp else folder.name
        if temp and len(enabled)==len(scan_options) and days==7:snapshot['cleanup']=total if visited else None
        scan_note.config(text=(f'{clean_mode}   /   {count} examinados   •   {len(candidates)} encontrados   •   {pretty_size(total)}'+(f'   •   {skips} inacessíveis' if skips else '')) if visited else 'Nenhuma pasta acessível.',fg=teal if visited else amber)
        clean_list(True)
        if not temp:scan_note.config(text=f'{folder}   •   {count} examinados   •   {len(candidates)} encontrados   •   {pretty_size(total)}'+(f'   •   {skips} inacessíveis' if skips else ''))
    meter(0) if temp else meter(None,'Buscando…')
    scan_note.config(text='Procurando arquivos…',fg=sky)
    job('clean',run_scan,finish,clean_fail);clean_controls()
def mark(how='one'):
    if cleaning():return
    if how=='all':marks.update(r[-1] for r in tables['clean'].rows)
    elif how=='none':marks.clear()
    else:
        row=selected('clean')
        if not row:return
        marks.symmetric_difference_update({row[-1]})
    rows=data['clean']
    for i,row in enumerate(rows):
        value='Sim' if row[-1] in marks else 'Não'
        if value!=row[0]:rows[i]=(value,)+row[1:]
    render('clean')
def show_bin(info):
    bin_info.config(text='Lixeira   ·   '+(f'{info[0]} itens   •   {pretty_size(info[1])}' if info else 'Tamanho indisponível'))
def refresh_bin():
    job('bin_size',trash_info,show_bin)
def empty_checked(expected,owner):
    if not expected or not expected[0] or trash_info()!=expected:
        raise RuntimeError('O conteúdo da Lixeira mudou. Revise os itens e tente novamente.')
    ole=ct.windll.ole32
    initialized=ole.CoInitializeEx(None,2)
    if initialized<0:raise RuntimeError('Não foi possível iniciar a operação da Lixeira.')
    try:result=ct.windll.shell32.SHEmptyRecycleBinW(wt.HWND(owner),None,0)
    finally:ole.CoUninitialize()
    return result,trash_info()
def empty_bin():
    if cleaning():return
    info=trash_info();show_bin(info)
    if not info:return messagebox.showwarning('Lixeira','Não foi possível consultar a Lixeira. Abra a Lixeira para revisar os itens.')
    if not info[0]:return messagebox.showinfo('Lixeira','A Lixeira já está vazia.')
    if not messagebox.askyesno('Esvaziar a Lixeira?',f'Excluir permanentemente todos os {info[0]} itens da Lixeira desta conta em todas as unidades ({pretty_size(info[1])})?\n\nIsso inclui itens fora da análise. Esta ação não pode ser desfeita.',icon='warning',default='no'):return
    owner=root.winfo_id()
    def finish(res):
        result,after=res;show_bin(after);clean_controls();meter(0,'Verificar')
        scan_note.config(text='Confira os itens restantes na Lixeira.',fg=amber)
        if result==0 and after and not after[0]:
            meter(100);scan_note.config(text='Lixeira esvaziada.',fg=teal)
            audit(f'Lixeira esvaziada • {info[0]} itens • {pretty_size(info[1])}');toast('Lixeira esvaziada.')
        else:messagebox.showinfo('Lixeira','Esvaziamento cancelado, incompleto ou não confirmado. Confira a Lixeira.')
    def failed(msg):
        meter(0,'Interrompido');scan_note.config(text=msg,fg=amber);clean_controls();refresh_bin();messagebox.showwarning('Lixeira',msg)
    meter(None,'Aguardando…');scan_note.config(text='Esvaziando a Lixeira pelo Windows…',fg=sky)
    job('empty_bin',lambda:empty_checked(info,owner),finish,failed);clean_controls()
def review_delete():
    if cleaning() or not marks:return
    selection={p:r for p,r in candidates.items() if p in marks}
    size=pretty_size(sum(r.size for r in selection.values()))
    hidden=len(marks.difference(r[-1] for r in tables['clean'].rows))
    dlg=tk.Toplevel(root);dlg.title('Revisar seleção');dlg.transient(root);dlg.configure(bg=bg);dlg.geometry('670x440');dlg.grab_set()
    ink(dlg,f'Excluir definitivamente {len(selection)} arquivo(s)?   •   {size}',14,fg,True).pack(anchor='w',padx=18,pady=14)
    if hidden:ink(dlg,f'Inclui {hidden} arquivo(s) fora do filtro atual.',10,amber,True).pack(anchor='w',padx=18)
    note='Os arquivos serão apagados sem passar pela Lixeira. Esta ação não pode ser desfeita.'
    if any(r.group in ('Grandes','Grandes e antigos','Antigos','Duplicatas') for r in selection.values()):note='Arquivos pessoais podem ser importantes mesmo quando antigos ou grandes. '+note
    ink_note=ink(dlg,note,10,amber,True);ink_note.config(wraplength=615);ink_note.pack(anchor='w',padx=18,pady=8)
    foot=box(dlg);foot.pack(side='bottom',fill='x',padx=18,pady=14)
    body=box(dlg);body.pack(fill='both',expand=True,padx=18)
    view=tk.Text(body,wrap='char',bg=card,fg=fg,font=('Segoe UI',10),bd=0,padx=10,pady=8)
    sb=ttk.Scrollbar(body,command=view.yview);sb.pack(side='right',fill='y');view.config(yscrollcommand=sb.set);view.pack(fill='both',expand=True)
    view.insert('end','\n\n'.join(f'{r.group}   •   {pretty_size(r.size)}\n{p}'+('\nManter original  ·  '+r.original if r.original else '') for p,r in selection.items()));view.config(state='disabled')
    def finish(res):
        meter(100);moved,errors=res
        total=pretty_size(sum(selection[p].size for p in moved))
        for p in moved:candidates.pop(p,None);marks.discard(p)
        if moved:snapshot['cleanup']=None
        remaining=len(selection)-len(moved)
        msg=f'{len(moved)} excluídos   •   {total}   •   {remaining} preservados'
        scan_note.config(text=msg,fg=amber if remaining else teal)
        clean_list(True);refresh_bin();audit('Limpeza • '+msg)
        if remaining:messagebox.showwarning('Limpeza',msg+'\nOs itens pendentes continuam marcados. Podem estar em uso, alterados ou inacessíveis. Refaça a análise.\n'+' '.join(errors))
    def confirm():
        dlg.destroy();meter(0)
        scan_note.config(text='Verificando os arquivos selecionados…',fg=sky)
        job('delete_files',lambda:delete_batch(selection,progress=lambda i,n:clean_progress(f'Exclusão   •   {i} de {n} arquivos processados',i*100//n)),finish,clean_fail);clean_controls()
    danger=action_button(foot,'Excluir permanentemente',confirm)
    danger.config(bg='#b4233a',fg='white',activebackground='#96142d',activeforeground='white');danger.pack(side='right')
    action_button(foot,'Cancelar',dlg.destroy).pack(side='right',padx=8);dlg.bind('<Escape>',lambda e:dlg.destroy())
clean=pages['clean']
bin_row=stack(clean,card,(0,8))
emblem(bin_row,0xe74d,sky).pack(side='left',padx=(12,6))
bin_info=ink(bin_row,'Lixeira',10,fg,True);bin_info.pack(side='left',fill='x',expand=True)
empty_btn=action_button(bin_row,'Esvaziar Lixeira',empty_bin);empty_btn.config(fg=amber,bg=warmbg);empty_btn.pack(side='right',padx=8,pady=6);cleanbuttons.append(empty_btn)
action_button(bin_row,'Abrir Lixeira',lambda:sp.Popen([str(system.parent/'explorer.exe'),'shell:RecycleBinFolder'])).pack(side='right')
clean_top=single(clean,card,10)
last_groups=set();scan_options={};scan_totals={}
tiles=stack(clean_top,card,(0,10))
for col,(group_name,caption) in enumerate([('Temporários','Temporários'),('Temp do Windows','Windows'),('Cache do navegador','Navegadores'),('Cache gráfico','Cache gráfico'),('Relatórios de falhas','Falhas')]):
    tiles.columnconfigure(col,weight=1,uniform='clean')
    tile=box(tiles,soft);tile.grid(row=0,column=col,sticky='nsew',padx=2)
    opt=scan_options[group_name]=tk.BooleanVar(value=True)
    check_btn=tk.Checkbutton(tile,text=caption,variable=opt,bg=soft,fg=fg,font=('Segoe UI Semibold',9),selectcolor=line,activebackground=soft,activeforeground=teal,anchor='w',cursor='hand2')
    check_btn.pack(fill='x',padx=3,pady=(4,0));cleanbuttons.append(check_btn)
    tile_line=stack(tile,soft,(0,5))
    tk.Label(tile_line,image=symbol([0xe8b7,0xe770,0xe774,0xe7f4,0xea39][col],sky),bg=soft).pack(side='left',padx=(6,3))
    total_label=scan_totals[group_name]=ink(tile_line,'—',11,fg,True);total_label.pack(side='left')
    total_label.config(cursor='hand2')
    def select_group(e,g=group_name):
        if g in categories:
            group_box.current(categories.index(g));filters['clean'].set('');clean_list()
    total_label.bind('<Button-1>',select_group)
line_clean=stack(clean_top,card,(0,7))
def clean_action(parent,title_,fn,primary=False):
    b=action_button(parent,title_,fn,primary);b.pack(side='left',padx=(0,6));cleanbuttons.append(b);return b
clean_action(line_clean,'Analisar agora',analyze,True)
ink(line_clean,'Idade mínima',9,mut).pack(side='left',padx=5)
age_box=ttk.Combobox(line_clean,state='readonly',width=9,values=('1 dia','7 dias','15 dias','30 dias'));age_box.current(1);age_box.pack(side='left',padx=(0,12))
clean_action(line_clean,'Escolher pasta',lambda:analyze(False))
cancel_btn=action_button(line_clean,'Cancelar',lambda:scanstop.set());cancel_btn.pack(side='right')
progress_row=stack(clean_top,card,(0,5))
clean_pct=ink(progress_row,'0%',10,teal,True);clean_pct.pack(side='right',padx=(8,0))
scan_note=ink(progress_row,'Pronto para analisar   •   Nenhum arquivo será excluído na análise.',10,mut);scan_note.pack(side='left',fill='x',expand=True)
scan_note.bind('<Configure>',lambda e:scan_note.config(wraplength=max(220,e.width-4)))
clean_bar=ttk.Progressbar(clean_top,style='App.Horizontal.TProgressbar',maximum=100,mode='determinate')
clean_bar.pack(fill='x')
bottom=box(clean,card);bottom.pack(side='bottom',fill='x',pady=(8,0))
remove_btn=action_button(bottom,'Revisar e excluir…',review_delete,True);remove_btn.pack(side='right',padx=10,pady=10)
ink(bottom,'Exclusão permanente',9,amber,True).pack(side='right',padx=4)
chosen=ink(bottom,'',10,teal,True);chosen.pack(side='left',padx=10,fill='x',expand=True)
chosen.bind('<Configure>',lambda e:chosen.config(wraplength=max(100,e.width-2)))
table('clean',[('Marcar',80),('Arquivo',190),('Tamanho',110),('Categoria',175),('Alterado',157),('Original preservado',350),('Caminho',400)],'O prazo considera a última alteração dos temporários, caches e relatórios de falhas. Escolher pasta procura arquivos de 100 MB ou mais, com 180 dias ou mais e duplicatas por conteúdo. A cópia mais antiga fica fora da seleção. Marcar todos inclui todos os resultados do filtro. A exclusão é permanente. Clique no tamanho de uma categoria para filtrar. Desmarcar limpa toda a seleção.')
entries['clean'].config(width=13)
categories=[];group_box=ttk.Combobox(bars['clean'],state='readonly',width=24);group_box.pack(side='left',padx=(0,6))
group_box.bind('<<ComboboxSelected>>',lambda e:clean_list())
clean_action(bars['clean'],'Marcar todos',lambda:mark('all'))
clean_action(bars['clean'],'Desmarcar',lambda:mark('none'))
sorts['clean']=(2,True)
tables['clean'].bind('<space>',lambda e:mark())
tables['clean'].bind('<ButtonRelease-1>',lambda e:mark() if e.x+e.widget.left<e.widget.widths[0] and e.y>=e.widget.header else None)
clean_list(True)
loaders['clean']=refresh_bin

def app_usage(day):
    return psrows(r"""[void][Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$p=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
$states=New-Object Windows.Networking.Connectivity.NetworkUsageStates
$start=[DateTimeOffset]::Parse('"""+day+"""')
$end=$start.AddDays(1);if($end -gt [DateTimeOffset]::Now){$end=[DateTimeOffset]::Now}
$op=$p.GetAttributedNetworkUsageAsync($start,$end,$states)
$typ=[System.Collections.Generic.IReadOnlyList[Windows.Networking.Connectivity.AttributedNetworkUsage]]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object {$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
$task=$m.MakeGenericMethod($typ).Invoke($null,@($op));$task.Wait()|Out-Null
$task.Result|ForEach-Object {[pscustomobject]@{app=$_.AttributionName;rx=$_.BytesReceived;tx=$_.BytesSent}}""")
def traffic(days=1):
    end=dt.date.today();start=end-dt.timedelta(days=days-1)
    def done(items):
        if items is not None:
            sums={}
            for r in items:
                v=sums.setdefault(r['app'] or 'Outros',[0,0]);v[0]+=r['rx'];v[1]+=r['tx']
            db.executemany('INSERT OR REPLACE INTO appusage VALUES(?,?,?,?)',[(str(end),k,*v) for k,v in sums.items()]);db.commit()
        rows=readings('SELECT app,sum(rx),sum(tx),sum(rx+tx) FROM appusage WHERE day>=? GROUP BY app ORDER BY 4 DESC',str(start))
        count=readings('SELECT count(distinct day) FROM appusage WHERE day>=?',str(start))[0][0]
        fill('traffic',[(a,round(b/1e6,2),round(c/1e6,2),round(d/1e6,2)) for a,b,c,d in rows])
        status('traffic',f'{count} de {days} dias com dados'+(' • Consulta indisponível. Use Dados do Windows.' if items is None else ' • Perfil de conexão atual'))
    status('traffic','Consultando consumo…');job('trafficview',lambda:app_usage(str(end)),done,lambda e:done(None))
page('traffic',[('Aplicativo',280),('Recebido MB',120),('Enviado MB',120),('Total MB',120)],'Soma das leituras diárias disponíveis desde o início do monitoramento. O Windows pode agrupar aplicativos ou restringir o acesso.',[('Dados do Windows',lambda:settings_uri('datausage')),('30 dias',lambda:traffic(30)),('7 dias',lambda:traffic(7)),('Hoje',traffic)])
loaders['traffic']=traffic
def ip_owner():
    row=pick('tcp')
    if not row:return
    ip=ipaddress.ip_address(row[2].rsplit(':',1)[0].strip('[]'))
    if not ip.is_global:return messagebox.showinfo('Organização','Endereço local ou reservado.')
    if not messagebox.askyesno('Consultar registro','Consultar '+str(ip)+' no serviço RDAP da ARIN e no registro regional responsável? A consulta externa revela esse endereço e seu IP público.'):return
    def lookup():
        with urllib.request.urlopen('https://rdap.arin.net/registry/ip/'+str(ip),timeout=10) as resp:info=json.load(resp)
        return f"{ip}\nRegistro de rede: {info.get('name','—')}\n{info.get('startAddress','')} – {info.get('endAddress','')}\n"+'\n'.join(str(v[3]) for ent in info.get('entities',[]) for v in ent.get('vcardArray',[None,[]])[1] if v[0] in ('fn','org'))
    job('rdap',lookup,lambda txt:messagebox.showinfo('Organização responsável',txt))
button(bars['tcp'],'Organização do IP',ip_owner).pack(side='right')
def ping():
    p=sp.run([str(system/'PING.EXE'),'-n','1','-w','1800','1.1.1.1'],stdout=sp.PIPE,creationflags=sp.CREATE_NO_WINDOW,timeout=5)
    m=re.search(rb'[=<]\s*(\d+)\s*ms',p.stdout,re.I)
    return int(m[1]) if m and not p.returncode else None
def showlat():
    rows=readings('SELECT * FROM latency ORDER BY t DESC LIMIT 120')
    good=[r[2] for r in rows if r[2]!=None]
    fill('stability',[(stamp(t),host,'Sem resposta' if ms is None else str(int(ms))+' ms') for t,host,ms in rows])
    status('stability',('Ativo' if cfg['ping'] else 'Pausado')+f'   •   {len(rows)} amostras   •   Média '+(fmt(statistics.mean(good))+' ms' if good else '—')+'   •   Sem resposta '+(fmt(100*(len(rows)-len(good))/len(rows))+'%' if rows else '—'))
    plot(latgraph,[([r[2] for r in reversed(rows)],teal)],max(good or [1]),'Latência em ms   /   × sem resposta    •    Pico '+str(int(max(good or [0])))+' ms')
def ping_toggle():
    if not cfg['ping'] and not messagebox.askyesno('Estabilidade','Enviar um ping a 1.1.1.1 (Cloudflare) a cada 10 segundos enquanto o Vigia estiver aberto?'):return
    cfg['ping']=not cfg['ping'];savecfg();showlat()
def storeping(ms):
    db.execute('INSERT INTO latency VALUES(?,?,?)',(now(),'1.1.1.1',ms));db.commit()
    if current_page=='stability':showlat()
    lost=sum(1 for t,m in readings('SELECT t,ms FROM latency WHERE t>? ORDER BY t DESC LIMIT 10',now()-120) if m is None)
    if lost>=3:once('loss','Três ou mais testes de rede sem resposta em dois minutos.')
page('stability',[('Data',220),('Destino',160),('Latência',180)],'Até 120 amostras recentes. O destino pode bloquear ICMP. A ausência de resposta não comprova queda da conexão.',[('Iniciar / pausar',ping_toggle)])
latgraph.bind('<Configure>',lambda e:showlat())
loaders['stability']=showlat
appart={};catalog={};favorites_only=False
def app_rows(args):
    code,out=invoke_winget(args+['--disable-interactivity'])
    if code:raise RuntimeError(out[-300:])
    lines=out.splitlines();rows=[]
    for i,s in enumerate(lines):
        if not i or not re.fullmatch(r'\s*-{8,}\s*',s):continue
        heads=list(re.finditer(r'\S+',lines[i-1].strip()))
        if len(heads)<3 or normalized(heads[1][0])!='id':continue
        for line_ in lines[i+1:]:
            if not line_.strip():break
            fields=[line_[v.start():heads[j+1].start() if j+1<len(heads) else None].strip() for j,v in enumerate(heads)]
            if not all(fields[:3]):continue
            src=fields[-1] if normalized(heads[-1][0]) in ('source','fonte','origem') else ''
            rows.append((fields[0],fields[1],fields[2],src))
        break
    if not rows:raise ValueError('Sem resultados legíveis.')
    return rows
def installed_apps():
    try:return app_rows(['list'])
    except Exception:
        rows=[]
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(hive,r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',0,winreg.KEY_READ|view) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                with winreg.OpenKey(key,winreg.EnumKey(key,i)) as sub:
                                    name=winreg.QueryValueEx(sub,'DisplayName')[0]
                                    version=attempt(winreg.QueryValueEx,sub,'DisplayVersion')
                                    rows.append((name,'—',version[0] if version else '—','Registro'))
                            except OSError:pass
                except OSError:pass
        return sorted(set(rows)) or None
def listapps(k):
    rows=catalog.get(k)
    if rows is None:fill(k,None);status(k,'Catálogo indisponível');return
    result=[]
    for name,pid,ver,src in rows:
        fav=pid in cfg['favorites'];result.append((name,'★' if fav else '☆',ver,pid,src))
    fill(k,[r for r in result if not favorites_only or r[1]=='★'])
    status(k,'Somente favoritos' if favorites_only else 'Catálogo do WinGet' if not result or result[0][-1]!='Registro' else 'Registro local • WinGet indisponível')
def receive_catalog(k,rows):
    catalog[k]=rows;listapps(k)
    if k=='installed' and rows:
        def finish(raw):
            for name,encoded in raw.items():
                try:appart[name]=ImageTk.PhotoImage(ImageOps.contain(Image.open(io.BytesIO(base64.b64decode(encoded))),(22,22)))
                except Exception:pass
            tables[k].paint()
        job('appicons',lambda:load_icons([(r[0],r[0]) for r in rows]) or {},finish,lambda _:None)
def search_apps():
    query=simpledialog.askstring('Explorar','Nome do aplicativo no WinGet')
    if not query or not query.strip() or query.startswith('-'):return
    filters['explore'].set('');fetch('explore',lambda:app_rows(['search','--query',query.strip(),'--source','winget']),lambda rows:receive_catalog('explore',rows))
def favorite(k):
    row=pick(k)
    if not row or row[3]=='—':return
    fav=cfg['favorites']
    if row[3] in fav:fav.remove(row[3])
    else:fav.append(row[3])
    savecfg();listapps(k)
def favmode(k):
    global favorites_only
    favorites_only=not favorites_only;listapps(k)
def change_app(k):
    row=pick(k)
    if not row:return
    name,_,ver,pid,src=row;install=k=='explore'
    if updating or checking or 'package' in busy or 'diagnosis' in busy:return messagebox.showinfo('Vigia','Há outra operação do WinGet em andamento.')
    if pid=='—' or not re.fullmatch(r'[a-zA-Z0-9][\w.\-+()]*',pid) or src not in ('winget','msstore',''):
        return messagebox.showinfo('Vigia','ID ou fonte indisponível. Use Aplicativos instalados nas configurações do Windows.')
    verb='Instalar' if install else 'Desinstalar'
    if not messagebox.askyesno(verb,f'{verb} {name} ({pid})?\n'+('Ao continuar você aceita os contratos da fonte e do pacote.' if install else 'Dados locais podem ser removidos. Salve seu trabalho.'),default='no'):return
    args=['install' if install else 'uninstall','--id',pid,'--exact','--disable-interactivity']
    if src:args+=['--source',src]
    if install:args+=['--accept-source-agreements','--accept-package-agreements']
    status(k,'Operação em andamento • '+name)
    def finish(result):
        code,out=result;msg=verb+' • '+pid+(' • código 0' if not code else f' • falha 0x{code:08X}')
        audit(msg);messagebox.showinfo('WinGet',msg+'\n'+out[-550:]);load_page('installed')
    job('package',lambda:invoke_winget(args),finish,lambda msg:(status(k,'Operação interrompida'),audit(verb+' • '+pid+' • erro'),messagebox.showerror('WinGet',msg)))
for key in ('installed','explore'):
    page(key,[('Aplicativo',230),('Fav.',75),('Versão',125),('ID',245),('Fonte',110)],'Selecione o aplicativo para marcar como favorito. O histórico de alterações fica em Relatórios.',[('Instalar' if key=='explore' else 'Remover',lambda k=key:change_app(k)),('★',lambda k=key:favorite(k)),('Favoritos',lambda k=key:favmode(k)),('Buscar' if key=='explore' else 'Windows',search_apps if key=='explore' else lambda:settings_uri('appsfeatures'))])
loaders['installed']=lambda:fetch('installed',installed_apps,lambda a:receive_catalog('installed',a))
status('explore','Use Buscar para pesquisar no catálogo do WinGet.');fill('explore',[])
def report_rows():
    rows=[]
    for days in (1,7,30):
        for period in (0,1):
            lo=now()-86400*days*(period+1);hi=lo+86400*days
            n,c,r,d,rx,tx=readings('SELECT count(*),avg(cpu),avg(ram),avg(disk),sum(rx),sum(tx) FROM samples WHERE t>? AND t<=?',lo,hi)[0]
            rows.append((str(days)+' d • '+('anterior' if period else 'atual'),str(n)+' coletas',*(fmt(v)+'%' if v is not None else '—' for v in (c,r,d)),volume(rx or 0) if n else '—',volume(tx or 0) if n else '—'))
    return rows
def reports():
    fill('reports',report_rows());status('reports','Médias e tráfego acumulado nos períodos monitorados')
def report_sections():
    return [('Desempenho',['Período','Amostras','CPU','RAM','Disco','Recebido','Enviado'],report_rows()),('Segurança',['Critério','Status','Peso','Ação'],data.get('security') or [('Sem leitura','','','')]),('Alertas',['Data','Nível','Mensagem'],[(stamp(t),l,m) for t,l,m in readings('SELECT * FROM alerts ORDER BY rowid DESC LIMIT 150')]),('Alterações e instalações',['Data','Evento'],[(stamp(t),m) for t,m in readings('SELECT * FROM changes ORDER BY rowid DESC LIMIT 200')])]
def write_report(path,sections):
    if str(path).lower().endswith('.csv'):
        with open(path,'w',newline='',encoding='utf-8-sig') as stream:
            writer=csv.writer(stream,delimiter=';')
            for title_,cols,rows in sections:
                writer.writerow([title_]);writer.writerow(cols)
                for row in rows:writer.writerow([("'"+str(v)) if str(v).startswith(('=','+','-','@')) else v for v in row])
                writer.writerow([])
    else:
        from reportlab.pdfgen import canvas
        from reportlab.lib.utils import simpleSplit
        pdf=canvas.Canvas(str(path),pagesize=(842,595));pdf.setTitle('Vigia | Relatório do sistema')
        def header():
            pdf.setFillColorRGB(.05,.12,.22);pdf.rect(0,525,842,70,fill=1,stroke=0)
            pdf.setFillColorRGB(.38,.92,.78);pdf.setFont('Helvetica-Bold',18);pdf.drawString(32,554,'VIGIA    /    Relatório do sistema')
            pdf.setFont('Helvetica',10);pdf.drawRightString(810,555,stamp(now())+'     |     '+str(pdf.getPageNumber()))
            return 500
        y=header()
        for name,cols,rows in sections:
            widths={7:[124,104,86,86,86,145,145],4:[220,118,56,382],3:[140,120,516],2:[140,636]}[len(cols)]
            def title_row(y):
                pdf.setFillColorRGB(.06,.2,.32);pdf.setFont('Helvetica-Bold',13);pdf.drawString(32,y,name)
                pdf.setFont('Helvetica-Bold',10);x=35
                for col,width in zip(cols,widths):pdf.drawString(x,y-22,col);x+=width
                return y-37
            if y<115:pdf.showPage();y=header()
            y=title_row(y)
            for i,row in enumerate(rows):
                lines=[simpleSplit(str(v),'Helvetica',9,width-12) or [''] for v,width in zip(row,widths)]
                height=max(map(len,lines))*12+8
                if y-height<32:pdf.showPage();y=title_row(header())
                pdf.setFillColorRGB(.92,.96,.99) if i%2==0 else pdf.setFillColorRGB(.98,.99,1)
                pdf.rect(32,y-height+10,776,height,fill=1,stroke=0);pdf.setFillColorRGB(.09,.18,.25);pdf.setFont('Helvetica',9)
                x=35
                for block,width in zip(lines,widths):
                    for j,txt in enumerate(block):pdf.drawString(x,y-12*j-3,txt)
                    x+=width
                y-=height
            y-=26
        pdf.save()
def export_report(ext):
    target=filedialog.asksaveasfilename(defaultextension='.'+ext,initialfile='Relatorio-Vigia.'+ext,filetypes=[(ext.upper(),'*.'+ext)])
    if target:
        sections=report_sections();job('export',lambda:write_report(target,sections),lambda _:messagebox.showinfo('Vigia','Relatório salvo em '+target))
def changes():
    actions_history()
page('reports',[('Período',145),('Amostras',120),('CPU',75),('RAM',75),('Disco',75),('Recebido',120),('Enviado',120)],'Janelas móveis de 24 h, 7 e 30 dias. Apenas períodos com o Vigia aberto. Os arquivos incluem segurança, alertas e alterações.',[('PDF',lambda:export_report('pdf')),('CSV',lambda:export_report('csv')),('Alterações',changes)])
loaders['reports']=reports
def arrange(k,title_,desc):
    area=box(pages[k],card);area.pack(fill='x',pady=(0,10))
    label(area,title_,13,fg,True).pack(anchor='w',padx=15,pady=(10,1))
    l=label(area,desc,10,mut);l.config(wraplength=650);l.pack(anchor='w',padx=15,pady=(0,8));return area
def backup():
    path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='Preferencias-Vigia.json',filetypes=[('JSON','*.json')])
    if path:Path(path).write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf8')
def restore():
    path=filedialog.askopenfilename(filetypes=[('JSON','*.json')])
    if not path:return
    obj=loadfile(Path(path),{})
    if not isinstance(obj,dict) or not isinstance(obj.get('cards'),list) or len(obj['cards'])!=4:return messagebox.showerror('Vigia','Backup inválido.')
    for key,v in settings_vars.items():
        if key in obj:v.set(obj[key])
    for key,v in zip(obj['cards'],cardvars):v.set(meta.get(key,('Processos',))[0])
    if isinstance(obj.get('favorites'),list):pending_favs[:]=[v for v in obj['favorites'] if isinstance(v,str)]
    messagebox.showinfo('Vigia','Revise os valores e clique em Salvar para aplicar.')
def save_options():
    try:
        new={k:v.get() for k,v in settings_vars.items()}
        if new['mode'] not in ('Essencial','Profissional'):raise ValueError()
        new['nickname']=new['nickname'].strip()[:30]
        if new['theme'] not in ['Claro','Escuro']:raise ValueError()
        for k in ('cpu','ram','disk','interval'):
            new[k]=int(new[k])
            if not (3<=new[k]<=60 if k=='interval' else 1<=new[k]<=100):raise ValueError()
        cards=[next(k for k in cardkeys if meta[k][0]==v.get()) for v in cardvars]
        if len(set(cards))<4:raise ValueError()
        if new['schedule'] and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',new['schedule']):raise ValueError()
    except Exception:return messagebox.showwarning('Vigia','Revise horários, limites, intervalo e escolha quatro cartões diferentes.')
    if new['schedule'] and new['schedule']!=cfg['schedule'] and not messagebox.askyesno('Atualização automática','Executar diariamente às '+new['schedule']+' enquanto o Vigia estiver aberto? Instala todos os pacotes elegíveis da lista com ID completo, aceita os contratos de pacotes e fontes e pode interromper aplicativos.',default='no'):return
    if autorun.get()!=is_autorun():
        if not messagebox.askyesno('Inicialização','Alterar a inicialização do Vigia no login desta conta?'):return
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,runkey,0,winreg.KEY_SET_VALUE) as key:
                if autorun.get():winreg.SetValueEx(key,'Vigia',0,winreg.REG_SZ,commandline())
                else:winreg.DeleteValue(key,'Vigia')
        except OSError as e:return messagebox.showerror('Inicialização',str(e))
    if pending_favs:cfg['favorites']=list(pending_favs);pending_favs.clear()
    remember_options()
    cfg.update(new,cards=cards);savecfg();audit('Preferências atualizadas');apply_mode();draw()
    dirty.config(text='Reabra para aplicar o tema' if (cfg['theme']=='Claro')!=light else '✓ Alterações salvas',fg=teal)
def is_autorun():return regvalues(winreg.HKEY_CURRENT_USER,runkey).get('Vigia',('',))[0]==commandline()
settings_vars={};cardvars=[];pending_favs=[]
settings_vars={k:tk.StringVar(value=str(cfg[k])) for k in ('interval','cpu','ram','disk','theme','schedule')}
settings_vars['mode']=tk.StringVar(value=cfg['mode'])
settings_vars['nickname']=tk.StringVar(value=cfg['nickname'])
for option in ('compactnav','motion'):settings_vars[option]=tk.BooleanVar(value=cfg[option])
settings_vars['native']=tk.BooleanVar(value=cfg['native'])
autorun=tk.BooleanVar(value=is_autorun())
cardkeys=['proc','svc','tcp','arp','users','smb','ports','alerts']
cardvars=[tk.StringVar(value=meta[k][0]) for k in cfg['cards']]
prefpage=pages['settings'];prefnav=stack(prefpage);prefbuttons={}
baropt=box(prefpage);baropt.pack(side='bottom',fill='x',pady=(8,0))
action_button(baropt,'Salvar alterações',save_options,True).pack(side='right')
def undo_options():
    pending_favs.clear()
    for key,var in settings_vars.items():var.set(cfg[key])
    for var,key in zip(cardvars,cfg['cards']):var.set(meta[key][0])
    autorun.set(is_autorun());dirty.config(text='Preferências salvas',fg=mut)
action_button(baropt,'Desfazer',undo_options).pack(side='right',padx=7)
dirty=ink(baropt,'',10,mut);dirty.pack(side='left')
boards['settings']=area(prefpage)
def switch_control(w,var):
    knob=tk.Canvas(w,bg=w['bg'],width=48,height=27,highlightthickness=0,cursor='hand2',takefocus=True)
    knob.pack(side='right',padx=(15,0))
    def toggle(e):var.set(not var.get())
    def paint(*a):
        knob.delete('all');on=var.get()
        knob.create_line(14,14,34,14,width=24,capstyle='round',fill=teal if on else ('#8295ad' if light else '#435572'))
        x=34 if on else 14
        knob.create_oval(x-9,5,x+9,23,fill='white',outline='')
    knob.bind('<Button-1>',toggle);knob.bind('<space>',toggle);paint()
    trace=var.trace_add('write',paint)
    knob.bind('<Destroy>',lambda e:var.trace_remove('write',trace))
def option_row(f,name,description,control):
    row=stack(f,f['bg'],(3,4));control(row)
    titlebox=box(row,f['bg']);titlebox.pack(fill='x',expand=True)
    words(titlebox,name,11,fg,True);words(titlebox,description,10,mut,space=(3,0))
def numeric(w,key,unit,lo,hi):
    var=settings_vars[key]
    wrap=box(w,w['bg']);wrap.pack(side='right',padx=(12,0))
    def increment(v):
        try:num=int(var.get())
        except ValueError:num=cfg[key]
        var.set(str(min(hi,max(lo,num+v))))
    action_button(wrap,'−',lambda:increment(-1)).pack(side='left')
    tk.Entry(wrap,textvariable=var,justify='center',width=5,relief='flat',bg=soft,fg=fg,insertbackground=teal,font=('Segoe UI Semibold',12)).pack(side='left',ipady=6,padx=3)
    action_button(wrap,'+',lambda:increment(1)).pack(side='left')
    ink(wrap,unit,10,mut).pack(side='left',padx=7)
def theme_preview(w,choice):
    f=box(w,('#eff4f9' if choice=='Claro' else '#090f19'));f.pack(fill='x')
    cv=tk.Canvas(f,height=89,width=1,bg=f['bg'],highlightthickness=0,cursor='hand2')
    cv.pack(fill='x')
    def preview(e):
        dark=choice=='Escuro';c='#22314a' if dark else '#ffffff';v='#88bcff' if dark else '#3d72bc';a='#55e3c1' if dark else '#006e5c';width=e.width
        cv.delete('all')
        def rect(x,y,x2,y2,color):cv.create_rectangle(x,y,x2,y2,fill=color,outline='')
        rect(9,8,59,81,c);rect(16,16,42,20,a)
        for i in range(4):rect(16,31+11*i,48,34+11*i,v)
        for i in range(3):
            pos=67+i*(width-72)/3
            rect(pos,8,pos+(width-72)/3-5,33,c);rect(pos+6,16,pos+24,20,[a,v,'#ae8df2'][i])
        rect(67,39,width-10,81,c)
        cv.create_line(*[(74+(width-92)*i/8,yy) for i,yy in enumerate([70,62,66,47,61,56,68,49,58])],width=2,fill=a)
    cv.bind('<Configure>',preview);cv.bind('<Button-1>',lambda e:settings_vars['theme'].set(choice))
    tk.Radiobutton(w,text=choice,variable=settings_vars['theme'],value=choice,fg=fg,bg=card,activeforeground=fg,activebackground=card,selectcolor=card,font=('Segoe UI Semibold',11),cursor='hand2').pack(anchor='w',pady=(8,0))
def pref_tab(name):
    for x,b in prefbuttons.items():b.configure(bg=accent if x==name else bg,fg=teal if x==name else mut)
    c,w=boards['settings'];c.yview_moveto(0)
    for old in w.winfo_children():old.destroy()
    if name=='Geral':
        mode_settings(w)
        f=single(w);heading(f,0xe7e8,'Execução')
        option_row(f,'Iniciar com o Windows','Abrir o Vigia quando você entrar nesta conta.',lambda row:switch_control(row,autorun))
        divider(f)
        option_row(f,'Modo compacto','Acompanhe CPU, memória e rede sobre as outras janelas.',lambda row:action_button(row,'Abrir',lambda:compact_mode()).pack(side='right'))
        f=single(w);heading(f,0xe895,'Atualizações de aplicativos')
        def time_field(row):
            b=box(row,soft);b.pack(side='right',padx=(12,0))
            tk.Entry(b,textvariable=settings_vars['schedule'],font=('Consolas',13),fg=fg,bg=soft,insertbackground=teal,width=7,justify='center',bd=0).pack(side='left',ipady=6)
            action_button(b,'Limpar',lambda:settings_vars['schedule'].set('')).pack(side='left')
        option_row(f,'Horário diário','Use HH:MM ou deixe em branco para desativar. O Vigia precisa estar aberto.',time_field)
    elif name=='Aparência':
        f=single(w)
        option_row(f,'Menu compacto','Use apenas ícones na lateral.',lambda row:switch_control(row,settings_vars['compactnav']))
        divider(f)
        option_row(f,'Animações','Transições e indicadores de uso.',lambda row:switch_control(row,settings_vars['motion']))
        strip(w,'Tema','Aplicado ao reabrir o Vigia')
        for f,t in zip(cols(w,2,card,12),('Escuro','Claro')):theme_preview(f,t)
        strip(w,'Atalhos da visão geral','Escolha quatro opções diferentes')
        for j in (0,2):
            for i,f in enumerate(cols(w,2,card,10)):
                ink(f,f'{i+j+1:02}',11,sky,True).pack(side='left',padx=(0,10))
                ttk.Combobox(f,width=14,state='readonly',values=[meta[key][0] for key in cardkeys],textvariable=cardvars[i+j],font=('Segoe UI',10)).pack(side='left',fill='x',expand=True,ipady=4)
    elif name=='Monitoramento':
        f=single(w);heading(f,0xe9d9,'Coleta e notificações')
        option_row(f,'Intervalo de coleta','De 3 a 60 segundos.',lambda row:numeric(row,'interval','s',3,60))
        divider(f)
        option_row(f,'Alertas do Windows','Mostrar avisos na área de notificações.',lambda row:switch_control(row,settings_vars['native']))
        f=single(w);heading(f,0xe7ed,'Limites de uso')
        words(f,'O alerta aparece após três leituras consecutivas no limite ou acima dele.',space=(0,10))
        for k,n in [('cpu','Processador'),('ram','Memória RAM'),('disk','Ocupação do disco')]:
            row=stack(f,card,(4,4));numeric(row,k,'%',1,100);ink(row,n,11,fg,True).pack(side='left')
    else:
        f=single(w);heading(f,0xe8b7,'Backup das preferências')
        option_row(f,'Exportar configurações','Salve o tema, limites, favoritos e demais preferências em um arquivo JSON.',lambda row:action_button(row,'Exportar',backup).pack(side='right'))
        divider(f)
        option_row(f,'Restaurar preferências','Revise as configurações importadas antes de salvar.',lambda row:action_button(row,'Importar',restore).pack(side='right'))
        f=single(w);heading(f,0xe81c,'Histórico local')
        words(f,'O histórico fica neste computador por até 90 dias. Os relatórios podem ser exportados em PDF ou CSV.',space=(0,10))
        action_button(f,'Abrir relatórios  →',lambda:show('reports')).pack(anchor='w')
for n in ('Geral','Aparência','Monitoramento','Backup'):
    b=action_button(prefnav,n,lambda x=n:pref_tab(x));b.pack(side='left',padx=(0,5));prefbuttons[n]=b
for var in [*settings_vars.values(),*cardvars,autorun]:var.trace_add('write',lambda *_:dirty.config(text='Alterações não salvas',fg=amber))
arrange('about','Vigia   /   4.3','Monitor de sistema e rede para Windows. Seu histórico é armazenado neste computador.')
arrange('about','Atalhos de teclado','Ctrl + K    Buscar uma tela ou tarefa\nCtrl + F    Filtrar a lista atual\nAlt + ←    Voltar à tela anterior\nF5    Atualizar\nEnter    Abrir os detalhes da linha selecionada')
arrange('about','Dados locais',str(base))
button(pages['about'],'Abrir pasta',lambda:os.startfile(base)).pack(anchor='w')
tray_ready=False
class NotifyIcon(ct.Structure):
    _fields_=[('size',wt.DWORD),('hwnd',wt.HWND),('id',wt.UINT),('flags',wt.UINT),('msg',wt.UINT),('icon',wt.HICON),('tip',wt.WCHAR*128),('state',wt.DWORD),('mask',wt.DWORD),('info',wt.WCHAR*256),('timeout',wt.UINT),('title',wt.WCHAR*64),('infoflag',wt.DWORD),('guid',ct.c_byte*16),('balloon',wt.HICON)]
tray=NotifyIcon();user32=ct.windll.user32;notify=ct.windll.shell32.Shell_NotifyIconW
def tray_message(level,msg):
    tray.flags=16;tray.info=msg[:250];tray.title='Vigia • '+level;tray.infoflag=2 if level!='Informação' else 1
    notify(1,ct.byref(tray))
def bringback():
    root.deiconify();root.lift();root.focus_force()
def minimize():
    if tray_ready:root.withdraw()
    else:root.iconify()
def setup_tray():
    global tray_ready,callback,prior
    path=Path(__file__).resolve().parent/'Vigia.ico'
    root.iconbitmap(str(path));root.update_idletasks()
    user32.GetParent.restype=wt.HWND;user32.LoadImageW.restype=wt.HANDLE
    tray.size=ct.sizeof(tray);tray.hwnd=user32.GetParent(wt.HWND(root.winfo_id()));tray.id=42;tray.flags=7;tray.msg=0x806a
    tray.icon=user32.LoadImageW(None,str(path),1,32,32,16);tray.tip='Vigia • Clique para abrir'
    if not tray.hwnd or not tray.icon:return
    setter=user32.SetWindowLongPtrW;setter.argtypes=[wt.HWND,ct.c_int,ct.c_void_p];setter.restype=ct.c_void_p
    call=user32.CallWindowProcW;call.restype=ct.c_ssize_t;call.argtypes=[ct.c_void_p,wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]
    @ct.WINFUNCTYPE(ct.c_ssize_t,wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM)
    def callback(hwnd,msg,w,l):
        if msg==tray.msg:
            if l in (0x202,0x205):root.after_idle(bringback)
            return 0
        return call(prior,hwnd,msg,w,l)
    prior=setter(tray.hwnd,-4,callback)
    if prior:tray_ready=bool(notify(0,ct.byref(tray)))
def shutdown_extra():
    if tray_ready:notify(2,ct.byref(tray))
    if globals().get('prior'):user32.SetWindowLongPtrW(tray.hwnd,-4,prior)
    db.close()
def compact_mode():
    win=tk.Toplevel(root);win.title('Vigia  •  Compacto');win.config(bg=card);win.attributes('-topmost',True);win.resizable(False,False)
    text=label(win,'',11,fg,True);text.pack(padx=18,pady=12)
    def tick():
        if not win.winfo_exists():return
        text.config(text='   •   '.join(k+' '+(fmt(v[0],0)+'%' if v[0] is not None else '—') for k,v in zip(('CPU','RAM','Disco'),resources))+'\n↓ '+metrics['rx']+'      ↑ '+metrics['tx']);win.after(1500,tick)
    def restore_root():win.destroy();bringback()
    button(win,'Expandir',restore_root).pack(fill='x');win.protocol('WM_DELETE_WINDOW',restore_root);tick();root.iconify();win.deiconify()
def schedule_run():
    if checking or updating or 'package' in busy or 'diagnosis' in busy:return
    cfg['lastcheck']=str(dt.date.today());savecfg();audit('Consulta programada do WinGet')
    start_store()
    def follow():
        if checking:root.after(1000,follow);return
        if cfg['schedule'] and packages and 'Não foi possível' not in storestatus['text'] and 'Lista parcial' not in storestatus['text'] and any(map(eligible,packages)):start_store('all',scheduled=True)
    root.after(1000,follow)
ticks=0
def periodic():
    global ticks
    try:
        if cfg['ping']:job('ping',ping,storeping,lambda _:storeping(None))
        if ticks%6==0:security_refresh();job('watchstartup',startup_snapshot,startup_changed,lambda _:None)
        if ticks%90==0 and current_page!='traffic':
            def store_usage(rows):
                sums=Counter()
                for r in rows:
                    for key in ('rx','tx'):sums[r['app'] or 'Outros',key]+=r[key]
                db.executemany('INSERT OR REPLACE INTO appusage VALUES(?,?,?,?)',[(str(dt.date.today()),a,sums[a,'rx'],sums[a,'tx']) for a,k in sums if k=='rx']);db.commit()
            job('traffic',lambda:app_usage(str(dt.date.today())),store_usage,lambda _:None)
        if cfg['schedule']==time.strftime('%H:%M') and cfg['lastcheck']!=str(dt.date.today()):schedule_run()
        ticks+=1
    finally:root.after(10000,periodic)
def init_extra():
    metrics['alerts']=str(readings('SELECT count(*) FROM alerts')[0][0])
    lastsecurity.update(loadfile(base/'Seguranca.json',{}))
    for name in ['samples','latency','alerts','changes']:db.execute('DELETE FROM '+name+' WHERE t<?',(now()-90*86400,))
    db.execute('DELETE FROM appusage WHERE day<?',(str(dt.date.today()-dt.timedelta(days=90)),));db.commit()
    attempt(setup_tray);init_four()
    for caption,code,fn in [('Bandeja' if tray_ready else 'Minimizar',0xe921,minimize),('Compacto',0xe8a7,compact_mode)]:
        ctrl=button(head,'  '+caption,fn);ctrl.config(bg=card,fg=fg,image=symbol(code,mut),compound='left',padx=8);ctrl.pack(side='right',padx=3)
    tick_extra();root.after(800,periodic)


process_tick=0;ring_fraction=1;lastplot=0;hourly=[];lastusage=0
snapshot={'updates':None,'cleanup':None,'startup':None,'integrity':None,'checked':None}
prevstart=None;disconnections=deque(maxlen=8);excess=Counter()
db.executescript("""CREATE TABLE IF NOT EXISTS habits(metric TEXT PRIMARY KEY,avg REAL,dev REAL,n INTEGER,last INTEGER);
CREATE TABLE IF NOT EXISTS preferences(t INTEGER,settings TEXT);""")
def greeting():
    h=time.localtime().tm_hour
    return ('Bom dia' if h<12 else 'Boa tarde' if h<18 else 'Boa noite')+', '+(cfg['nickname'] or account)
def history_plot():
    global hourly,lastplot
    lastplot=now()
    hourly=readings('SELECT t/900,avg(cpu),avg(ram) FROM samples WHERE t>=? GROUP BY t/900 ORDER BY 1',lastplot-86400)
def rating():
    good=known=0
    for i,(key,weight) in enumerate([('cpu',15),('ram',15),('disk',15)]):
        val=resources[i][0]
        if val is not None:
            known+=weight;good+=weight if val<cfg[key] else 0
    for _,mark,weight,_ in data.get('security') or []:
        if mark!='Sem leitura':known+=weight*.35;good+=weight*.35 if mark=='Atendido' else 0
    if snapshot['updates'] is not None:
        known+=10;good+=10 if not snapshot['updates'] else 0
    if current:
        known+=10;good+=10
    elif clock['text']:known+=10
    return (round(100*good/known) if known>=50 else None,round(known))
def priorities():
    items=[]
    for i,key in enumerate(('cpu','ram','disk')):
        if limits[key]>=3:items.append((['Revisar uso da CPU','Revisar uso de memória','Liberar espaço em disco'][i],'clean' if i==2 else 'proc',amber))
    review=sum(1 for r in data.get('security') or [] if r[1]=='Revisar')
    if review:items.insert(0,(f'Revisar proteção ({review})','security',amber))
    u=snapshot['updates'];v=snapshot['cleanup']
    items.append(('Consultar atualizações' if u is None else f'Atualizações pendentes: {u}' if u else 'Aplicativos em dia','updates',sky if u is None else amber if u else teal))
    items.append(('Verificar espaço recuperável' if v is None else 'Temporários: '+volume(v),'clean',sky))
    items.append(('Revisar inicialização' if not snapshot['startup'] else f'Inicialização: {snapshot["startup"]} opcionais','startup',sky))
    return items
def once(key,msg):
    if now()-lastalert.get(key,0)>1800:
        lastalert[key]=now();alert('Atenção',msg)
def offline_event():
    disconnections.append(now())
    if len(disconnections)>=3 and now()-disconnections[-3]<900:once('drops','A conexão caiu três vezes em menos de 15 minutos.')
def startup_snapshot():
    return {(scope,n):cmd for scope,h in [('Usuário',winreg.HKEY_CURRENT_USER),('Computador',winreg.HKEY_LOCAL_MACHINE)] for n,(cmd,t) in regvalues(h,runkey).items()}
def startup_changed(raw):
    global prevstart
    if prevstart is not None:
        for key in raw:
            if key not in prevstart:alert('Informação','Nova entrada de inicialização • '+key[1])
            elif raw[key]!=prevstart[key]:alert('Atenção','Comando de inicialização alterado • '+key[1])
    prevstart=raw
def observe_usage():
    global lastusage
    if now()-lastusage<30:return
    lastusage=now()
    values={}
    if resources[0][0] is not None:values['CPU']=resources[0][0]
    for p in procs or []:
        if p['sid']==sid:
            key='RAM '+p['name'].lower();values[key]=values.get(key,0)+(p['mem'] or 0)/1e6
    history={m:(a,b,n) for m,a,b,n in readings('SELECT metric,avg,dev,n FROM habits')}
    updates=[]
    for k,v in values.items():
        avg,dev,n=history.get(k,(v,0,0));diff=v-avg
        trigger=diff>max(4*dev,30 if k=='CPU' else max(250,avg*.6)) and (k!='CPU' or v>70)
        excess[k]=excess[k]+1 if n>=20 and trigger else 0
        if excess[k]==3:
            once(k,(f'CPU em {v:.0f}% • média habitual de {avg:.0f}%.' if k=='CPU' else f'{k[4:]} usa {volume(v*1e6)} de memória. Média habitual: {volume(avg*1e6)}.'))
        alpha=1/min(60,n+1)
        updates.append((k,avg+diff*alpha,dev+(abs(diff)-dev)*alpha,n+1,now()))
    for key in list(excess):
        if key not in values:excess.pop(key)
    db.executemany('INSERT OR REPLACE INTO habits VALUES (?,?,?,?,?)',updates);db.commit()
def advanced_filter(k,row,term):
    if term in ' '.join(map(str,row)).casefold():return True
    if k=='tcp' and term in display(k,3,row[3]).casefold():return True
    cols_={normalized(c[0]):idx for idx,c in enumerate(tables[k].cols)}
    for part in term.split():
        if ':' in part and normalized(part.split(':',1)[0]) in cols_:
            name,value=part.split(':',1)
            if normalized(value) not in normalized(str(row[cols_[normalized(name)]])):return False
        elif normalized(part) not in normalized(' '.join(map(str,row))):return False
    return True
def toast(msg,c=None):
    if root.state()!='normal' and root.state()!='zoomed':return
    if hasattr(root,'tip') and root.tip.winfo_exists():root.tip.destroy()
    b=root.tip=tk.Frame(root,bg=card,highlightthickness=1,highlightbackground=c or teal)
    b.place(relx=1,rely=1,x=-24,y=-25,anchor='se')
    button(b,'×',b.destroy).pack(side='right',padx=8)
    t=ink(b,msg,10,c or teal,True);t.config(wraplength=340);t.pack(padx=14,pady=12)
    b.after(4600,b.destroy)
def mode_settings(w):
    f=single(w);heading(f,0xe77b,'Experiência')
    def choose(row):
        ttk.Combobox(row,state='readonly',textvariable=settings_vars['mode'],width=16,values=['Essencial','Profissional']).pack(side='right',ipady=5,padx=6)
    option_row(f,'Modo de exibição','Essencial resume as listas. Profissional mostra todas as colunas e os dados de rede.',choose)
    divider(f)
    def field(row):
        tk.Entry(row,textvariable=settings_vars['nickname'],relief='flat',bg=soft,fg=fg,insertbackground=teal,font=('Segoe UI',11),width=18).pack(side='right',ipady=6,padx=6)
    option_row(f,'Como chamar você','Deixe em branco para usar o nome da conta.',field)
def apply_mode():
    for k,t in tables.items():
        if k in essential and t.simple!=(cfg['mode']=='Essencial'):t.toggle(column_switch[k])
    compact_rail(cfg['compactnav'])
    toast('Modo '+cfg['mode']+' aplicado')
    refresh.set()
def switch_mode():
    cfg['mode']='Profissional' if cfg['mode']=='Essencial' else 'Essencial'
    settings_vars['mode'].set(cfg['mode']);savecfg();apply_mode();show(current_page,False)
def compact_rail(small_):
    mode_btn.config(text='Modo: '+cfg['mode']+'  ⇄')
    if small_:
        sidebar.pack_forget();thin.pack(before=body,side='left',fill='y')
        for key,b in slim_buttons.items():b.config(bg=greenbg if key==current_page else side)
    else:
        thin.pack_forget()
        if not sidebar.winfo_manager():sidebar.pack(before=body,side='left',fill='y')
        nav_layout(current_page)
def toggle_rail():
    cfg['compactnav']=not cfg['compactnav'];settings_vars['compactnav'].set(cfg['compactnav']);savecfg();compact_rail(cfg['compactnav'])
slide_timer=None
def slide_line(k,n):
    global ring_fraction,slide_timer
    slide_timer=None
    if current_page!=k:return
    if k=='home':
        ring_fraction=1-(1-n/12)**3
        for i,(pct,_) in enumerate(resources):
            if pct is not None:dashboard.itemconfigure('gauge'+str(i),extent=-min(359.99,pct*3.6)*ring_fraction)
        val=rating()[0]
        if val is not None:dashboard.itemconfigure('healthArc',extent=-min(359.99,val*3.6)*ring_fraction)
    if n<12:
        underline.place(in_=title,x=0,rely=1,y=-2,height=2,relwidth=n/12);slide_timer=root.after(18,lambda:slide_line(k,n+1))
    else:underline.place_forget();ring_fraction=1
def startup_wizard():
    win=tk.Toplevel(root,bg=bg);win.title('Boas-vindas ao Vigia');win.transient(root);win.grab_set()
    win.geometry(f'590x455+{root.winfo_rootx()+80}+{root.winfo_rooty()+55}')
    b=box(win);b.pack(fill='both',expand=True,padx=23,pady=18)
    words(b,'Bem-vindo ao Vigia',20,fg,True);words(b,'Escolha o nível de detalhe. Você pode trocar de modo depois.',space=(2,14))
    choice=tk.StringVar(value=cfg['mode'])
    for name,desc in [('Essencial','Resumo das informações e explicações em linguagem simples.'),('Profissional','Endereços, identificadores e colunas técnicas nas listas.')]:
        f=single(b,card,12)
        tk.Radiobutton(f,text=name,variable=choice,value=name,font=('Segoe UI Semibold',12),bg=card,fg=fg,selectcolor=card,activebackground=card,activeforeground=fg).pack(anchor='w')
        words(f,desc,margin=6)
    nick=tk.StringVar(value=cfg['nickname'])
    words(b,'Nome na tela inicial (opcional)',10,mut)
    tk.Entry(b,textvariable=nick,relief='flat',fg=fg,bg=card,insertbackground=teal,font=('Segoe UI',12)).pack(fill='x',ipady=6,pady=6)
    def done():
        cfg.update(welcomed=True,mode=choice.get(),nickname=nick.get().strip()[:30]);savecfg();win.destroy()
        settings_vars['mode'].set(cfg['mode']);settings_vars['nickname'].set(cfg['nickname']);dirty.config(text='');apply_mode();draw()
    button(b,'Começar',done,True).pack(side='right',pady=6)
    button(b,'Agora não',win.destroy).pack(side='left')
def remember_options():
    db.execute('INSERT INTO preferences VALUES(?,?)',(now(),json.dumps({key:cfg[key] for key in [*settings_vars,'cards']})))
    db.execute('DELETE FROM preferences WHERE rowid NOT IN (SELECT rowid FROM preferences ORDER BY rowid DESC LIMIT 15)');db.commit()
def actions_history():
    win=tk.Toplevel(root,bg=bg);win.title('Histórico de ações');win.transient(root)
    win.geometry('750x525');w=box(win);w.pack(fill='both',expand=True,padx=16,pady=14)
    words(w,'Histórico de ações',16,fg,True)
    words(w,'Você pode reverter as preferências ou restaurar uma entrada de inicialização pausada.',space=(5,10))
    txt=tk.Text(w,bg=card,fg=fg,wrap='word',font=('Segoe UI',10),height=8,relief='flat',padx=12,pady=9)
    txt.pack(fill='both',expand=True,pady=6)
    for t,m in readings('SELECT * FROM changes ORDER BY rowid DESC LIMIT 250'):txt.insert('end',stamp(t)+'   •   '+m+'\n\n')
    txt.config(state='disabled')
    def undo():
        last=readings('SELECT settings FROM preferences ORDER BY rowid DESC LIMIT 1')
        if not last:return messagebox.showinfo('Vigia','Não há uma configuração anterior salva.')
        values=json.loads(last[0][0])
        for key,v in settings_vars.items():v.set(values[key])
        for var,k in zip(cardvars,values['cards']):var.set(meta[k][0])
        win.destroy();show('settings');pref_tab('Geral');toast('Revise as preferências anteriores e salve para aplicar.')
    button(w,'Preferências anteriores',undo).pack(side='left')
    button(w,'Restaurar inicialização',lambda:(win.destroy(),show('startup'),filters['startup'].set('Pausado'))).pack(side='left',padx=6)
    button(w,'Abrir Lixeira',lambda:sp.Popen([str(system.parent/'explorer.exe'),'shell:RecycleBinFolder'])).pack(side='right')
def win_integrity():
    if not elevated:return ('Indisponível','Abra como administrador para verificar arquivos protegidos.')
    p=sp.run([str(system/'sfc.exe'),'/verifyonly'],stdout=sp.PIPE,stderr=sp.STDOUT,creationflags=sp.CREATE_NO_WINDOW,timeout=1200)
    msg=p.stdout.decode('utf-16le' if b'\x00' in p.stdout else 'utf-8','replace')
    val=normalized(msg)
    if 'naoencontrounenhuma' in val and 'integridade' in val or 'didnotfindanyintegrityviolations' in val:return 'Normal','Nenhuma violação de integridade encontrada.'
    if 'foundintegrityviolations' in val or 'encontrouviolacoesdeintegridade' in val or 'foundcorruptfiles' in val:return 'Prioridade','O Windows encontrou arquivos com problemas. Consulte a manutenção do sistema.'
    return 'Indisponível','Resultado inconclusivo. Consulte o registro CBS do Windows.'
def query_outdated():
    rc,raw=invoke_winget(['upgrade','--disable-interactivity'])
    if rc==0x8a15002b and not re.search('failed|falha|error|erro',raw,re.I):return 0
    if rc:return None
    rows,partial=parse_packages(raw)
    return None if partial else len(rows)
def real_icons():
    files=icon_files();out=[]
    for key,path in files.items():
        n=Path(path).stem.lower()
        if n not in ('setup','uninstall','unins000','msiexec','update','explorer'):out.append((key,n))
    return load_icons(out) or {}
def keep_icons(pics):
    for k,v in pics.items():
        try:appart[k]=ImageTk.PhotoImage(ImageOps.contain(Image.open(io.BytesIO(base64.b64decode(v))),(22,22)))
        except Exception:pass
    if current_page in tables:tables[current_page].paint()
def temp_estimate():
    records,_,_,visited=scan_sources(sources())
    return sum(r.size for r in records.values()) if visited else None
def diag_run(deep):
    results={}
    tasks=[('security',security_scan),('drives',volumes),('updates',query_outdated),('startup',startup_snapshot),('cleanup',temp_estimate),('network',lambda:ps(net))]
    if deep:tasks.append(('integrity',win_integrity))
    for i,(k,fn) in enumerate(tasks):
        if halt.is_set():break
        extraq.put(('diag_step',diag_step,(i,len(tasks),k),False))
        results[k]=attempt(fn)
    return results
def diag_step(payload):
    i,n,k=payload;diagbar.configure(maximum=n,value=i)
    title_={'security':'Proteção do Windows','drives':'Discos','updates':'Aplicativos','startup':'Inicialização','cleanup':'Arquivos temporários','network':'Conectividade','integrity':'Integridade do Windows'}[k]
    scaninfo.config(text=f'{i+1} de {n}  •  {title_}')
def diagnosis_done(result):
    global findings
    findings=[]
    def add(level,name,detail,page):
        findings.append((level,name,detail,page))
    security_result(result.get('security') or {})
    for name,mark,weight,tip in data['security']:
        if mark=='Revisar':add('Prioridade',name,tip,'security')
    incomplete=sum(1 for a,b,*_ in data['security'] if b=='Sem leitura')
    if incomplete:add('Indisponível','Segurança',f'{incomplete} verificações sem leitura. Confira os perfis na Central de segurança.','security')
    elif not findings:add('Normal','Segurança','Todos os critérios foram atendidos.','security')
    for i,k in enumerate(('cpu','ram')):
        v=resources[i][0];name=['Processador','Memória RAM'][i]
        if v is None:add('Indisponível',name,'Aguardando uma nova leitura.','perf')
        elif v>=cfg[k]:add('Atenção',name,fmt(v)+'% de uso. Confira os programas que mais consomem recursos.','proc')
        else:add('Normal',name,fmt(v)+'% de uso na última coleta.','perf')
    for drive,total,used,free,pct in result.get('drives') or []:
        add('Atenção' if pct>=cfg['disk'] else 'Normal','Unidade '+drive,fmt(free)+' GiB livres de '+fmt(total)+' GiB.','storage')
    if not result.get('drives'):add('Indisponível','Armazenamento','O Windows não retornou as unidades.','storage')
    u=result.get('updates');v=result.get('cleanup')
    add('Indisponível' if u is None else 'Atenção' if u else 'Normal','Atualizações','O WinGet não retornou a lista completa.' if u is None else f'{u} atualizações disponíveis.','updates')
    add('Indisponível' if v is None else 'Sugestão' if v else 'Normal','Limpeza','Não foi possível ler a pasta temporária.' if v is None else volume(v)+' em temporários, caches e relatórios de sete dias ou mais. Revise antes de remover.','clean')
    startup=result.get('startup');optional_count=None
    if startup is not None:
        optional_count=sum(any(re.search(r'(?i)(?:^|[\\/"])'+re.escape(a)+r'\.exe\b',cmd) for a in apps) for cmd in startup.values())
    add('Indisponível' if startup is None else 'Sugestão' if optional_count else 'Normal','Inicialização','Consulta indisponível.' if startup is None else f'{len(startup)} entradas Run encontradas. {optional_count} possivelmente opcionais.','startup')
    n=result.get('network')
    add('Normal' if n else 'Indisponível','Conectividade',n['name']+' com gateway. Use Estabilidade para testar a conexão externa.' if n else 'Sem leitura de uma interface ativa com gateway.','stability')
    state,msg=result.get('integrity') or (('Indisponível','Não foi possível concluir a verificação.') if 'integrity' in result else ('Opcional','Selecione a verificação de arquivos protegidos para incluir esta etapa.'))
    add(state,'Integridade do Windows',msg,'health')
    snapshot.update(updates=u,cleanup=v,startup=optional_count,checked=now(),integrity=state)
    diagbar.configure(value=diagbar['maximum']);scanbutton.config(state='normal')
    scaninfo.config(text='Última análise  •  '+stamp(now()))
    paint_diagnosis();draw()
    msg=f"Diagnóstico • {sum(f[0] in ('Prioridade','Atenção') for f in findings)} itens para revisar"
    audit(msg);toast(msg)
def paint_diagnosis():
    c,w=boards['diagnostic']
    for child in w.winfo_children():child.destroy()
    score,coverage=rating()
    f=single(w,accent)
    heading(f,0xe9f9,'Saúde do computador',sky,('Parcial' if coverage<100 else 'Completa'),sky)
    words(f,(str(score)+' / 100' if score is not None else 'Dados insuficientes')+'   •   '+str(coverage)+'% dos critérios avaliados',14,fg,True)
    if score is not None:mini_bar(f,score,teal if score>=80 else amber)
    words(f,'O índice considera os critérios com leitura. Segurança vale 35 pontos. CPU, RAM e disco valem 15 cada. Rede local e atualizações valem 10 cada. A pontuação exige cobertura de pelo menos 50%.',9,mut,space=(8,0))
    if not findings:
        words(single(w),'A análise verifica o uso de recursos, as proteções, os aplicativos, a inicialização, os discos e a conexão. Nenhum arquivo será excluído e nenhum aplicativo será atualizado.')
    for rank,color in [('Prioridade',amber),('Atenção',amber),('Sugestão',sky),('Indisponível',mut),('Normal',teal),('Opcional',mut)]:
        rows=[x for x in findings if x[0]==rank]
        if not rows:continue
        strip(w,rank,str(len(rows))+' itens' if len(rows)>1 else '1 item')
        f=single(w)
        for j,(_,name,detail,page) in enumerate(rows):
            if j:divider(f)
            row=stack(f,card,(0,2));action_button(row,'Abrir  →',lambda page=page:show(page)).pack(side='right',padx=(15,0))
            info=box(row,card);info.pack(fill='x',expand=True)
            words(info,name,11,color,True);words(info,detail,10,mut,space=(3,0))
def start_diagnosis():
    if current_page!='diagnostic':show('diagnostic')
    if 'diagnosis' in busy:return
    if checking or updating or 'package' in busy or 'diagnosis' in busy:return toast('Aguarde a operação do WinGet e tente novamente.',amber)
    def failed(reason):
        scanbutton.config(state='normal');scaninfo.config(text='Análise interrompida. Tente novamente.');toast(reason,amber)
    scanbutton.config(state='disabled');scaninfo.config(text='Preparando análise…');diagbar.configure(value=0)
    deep=deep_scan.get();job('diagnosis',lambda:diag_run(deep),diagnosis_done,failed)
def version_check():
    path=filedialog.askopenfilename(title='Escolha um instalador do Vigia para comparar',filetypes=[('Aplicativo do Windows','*.exe')])
    if not path:return
    def read():
        file=Path(path)
        if not localfile(path):raise ValueError('Escolha um arquivo local.')
        raw=ps('$v=[Diagnostics.FileVersionInfo]::GetVersionInfo('+quote(path)+');[pscustomobject]@{name=$v.ProductName;ver=$v.ProductVersion}')
        if raw.get('name')!='Vigia' or not re.fullmatch(r'\d+(\.\d+){1,3}',raw.get('ver') or ''):raise ValueError('Arquivo sem metadados de versão do Vigia.')
        ver=raw['ver'];parts=[int(n) for n in ver.split('.')]
        newer=(parts+[0]*4)[:4]>[4,3,0,0]
        return ('Versão mais recente disponível' if newer else 'Este arquivo não é mais recente')+' • '+ver+'\n\nA comparação usa os metadados do arquivo e não certifica sua procedência. Só instale arquivos de origem confiável.'
    job('release',read,lambda msg:messagebox.showinfo('Vigia 4.3',msg))
def splash():
    root.withdraw()
    win=tk.Toplevel(root,bg=side);win.overrideredirect(True)
    win.geometry(f'375x178+{(root.winfo_screenwidth()-375)//2}+{(root.winfo_screenheight()-178)//2}')
    logo=tk.Label(win,image=brandicon,bg=side);logo.pack(pady=(24,4))
    ink(win,'Vigia',19,fg,True).pack()
    ink(win,'Preparando o painel…',10,mut).pack(pady=(5,15))
    meter=ttk.Progressbar(win,mode='indeterminate',style='App.Horizontal.TProgressbar');meter.pack(fill='x',side='bottom');meter.start(12)
    def finish():
        meter.stop();win.destroy();root.deiconify();root.lift();show('home',False)
        if not cfg['welcomed']:root.after(400,startup_wizard)
    root.after(650,finish)
def init_four():
    global ring_fraction
    db.execute('DELETE FROM habits WHERE last<?',(now()-90*86400,));db.commit()
    history_plot();compact_rail(cfg['compactnav'])
    if cfg['motion']:splash()
    elif not cfg['welcomed']:root.after(500,startup_wizard)
    root.after(3000,initial_summary)
    root.after(5500,lambda:job('real_icons',real_icons,keep_icons,lambda _:None))
def initial_summary():
    if not checking and not updating and not ('diagnosis' in busy or 'package' in busy):
        def finish(u):
            if not checking and not updating:snapshot['updates']=u;draw()
        job('count_updates',query_outdated,finish,lambda _:None)
def mini_tip(e,name):
    hint_rail.config(text=name);hint_rail.place(x=e.widget.winfo_rootx()-root.winfo_rootx()+54,y=max(2,e.widget.winfo_rooty()-root.winfo_rooty()));hint_rail.lift()
def hide_tip(e=None):hint_rail.place_forget()
mode_btn=button(fixed,cfg['mode'],switch_mode);mode_btn.pack(fill='x',padx=10,pady=(0,7))
thin=box(root,side);slim_buttons={}
hint_rail=ink(root,'',10,fg,True);hint_rail.configure(bg=line,padx=10,pady=5)
thin_menu=button(thin,'☰',toggle_rail);thin_menu.pack(fill='x',padx=4,pady=(12,6))
button(brand,'☰',toggle_rail).pack(side='right')
sc=tk.Canvas(thin,bg=side,bd=0,highlightthickness=0,width=56);sc.pack(fill='both',expand=True)
slim=box(sc,side);sc.create_window(0,0,window=slim,width=56,anchor='nw')
slim.bind('<Configure>',lambda e:sc.config(scrollregion=sc.bbox('all')))
for key,name,glyph in nav:
    b=button(slim,'',lambda key=key:show(key));b.config(image=navimages[key],bg=side,pady=7,padx=6);b.pack(padx=4,pady=1,fill='x',ipady=6)
    b.bind('<Enter>',lambda e,name=name:mini_tip(e,name));b.bind('<Leave>',hide_tip);b.bind('<MouseWheel>',lambda e:(hide_tip(),sc.yview_scroll(-int(e.delta/120)*3,'units')))
    slim_buttons[key]=b
sc.bind('<MouseWheel>',lambda e:sc.yview_scroll(-int(e.delta/120)*3,'units'))
underline=tk.Frame(head,bg=teal)
findings=[];deep_scan=tk.BooleanVar(value=False)
diag=pages['diagnostic'];rowdiag=stack(diag)
scanbutton=action_button(rowdiag,'Analisar computador',start_diagnosis,True);scanbutton.pack(side='right')
scaninfo=ink(rowdiag,'Pronto para analisar',10,mut);scaninfo.pack(side='left')
diagbar=ttk.Progressbar(diag,mode='determinate',style='App.Horizontal.TProgressbar',maximum=7);diagbar.pack(fill='x',pady=(0,6))
tk.Checkbutton(diag,text='Verificar arquivos protegidos do Windows (requer administrador e pode demorar)',variable=deep_scan,bg=bg,fg=mut,selectcolor=line,activebackground=bg,activeforeground=fg).pack(anchor='w',pady=(0,8))
boards['diagnostic']=area(diag);loaders['diagnostic']=paint_diagnosis
pref_tab('Geral')
button(bars['events'],'Ações e restauração',actions_history).pack(side='right')
aboutbar=box(pages['about']);aboutbar.pack(fill='x',pady=10)
button(aboutbar,'Comparar instalador',version_check).pack(side='left')
button(aboutbar,'Boas-vindas',startup_wizard).pack(side='left',padx=6)
button(aboutbar,'Alternar modo',switch_mode).pack(side='left')
for btn in [*buttons.values(),searchnav]:
    btn.configure(font=('Segoe UI Variable Text' if 'Segoe UI Variable Text' in tkfont.families() else 'Segoe UI Semibold',10))


def pump():
    try:
        changed=False
        while not Q.empty():receive(*Q.get());changed=True
        if changed:draw()
    finally:root.after(250,pump)
def close():
    if {'delete_files','empty_bin'}&busy:messagebox.showinfo('Limpeza','Aguarde o fim da limpeza antes de sair.');return
    if updating or 'package' in busy:
        messagebox.showinfo('Atualizações','Aguarde o término do WinGet antes de fechar o Vigia. Você pode minimizar a janela.')
        return
    halt.set();refresh.set();pool.shutdown(wait=False,cancel_futures=True)
    for task in root.tk.call('after','info'):
        try:root.after_cancel(task)
        except tk.TclError:pass
    shutdown_extra();root.destroy()
def start():
    init_extra();show('home');event('Vigia iniciado');root.protocol('WM_DELETE_WINDOW',close)
    threading.Thread(target=collector,daemon=True).start();pump();root.mainloop()
if __name__=='__main__':
    if '--selftest' in sys.argv:
        root.withdraw()
        assert len(pages)==29
        with tempfile.TemporaryDirectory() as td:
            write_report(Path(td)/'test.pdf',report_sections())
            assert (Path(td)/'test.pdf').stat().st_size>1000
        db.close();root.destroy()
    else:start()

