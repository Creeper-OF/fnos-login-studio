"""Build reversible early styling for the native fnOS login page."""
import re

HOOK = '<script defer src="/fnos-login-theme/inject.js"></script>'
EARLY = ('<script>document.write(\'<link rel="stylesheet" href="/fnos-login-theme/early.css?v=\'+Date.now()+\'">\')</script>'
         '<script>document.documentElement.classList.add("theme-pending");'
         'setTimeout(()=>document.documentElement.classList.remove("theme-pending"),2500)</script>')

def apply_to_index(source):
    source=source.replace(EARLY,'').replace(HOOK,'')
    if '</head>' not in source or 'id="root"' not in source:
        raise ValueError('飞牛页面结构已变化，无法安全应用主题')
    return source.replace('</head>', EARLY+HOOK+'</head>', 1)

def remove_from_index(source):
    return source.replace(EARLY,'').replace(HOOK, '')

def early_css(config):
    if not config.get('enabled'):return ''
    color=config.get('color');fit=config.get('fit');name=config.get('background')
    if not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise ValueError('背景颜色不正确')
    if fit not in ('cover','contain','fill','repeat'):raise ValueError('显示方式不正确')
    try: x=float(config['x']);y=float(config['y']);px=float(config.get('portraitX',50));py=float(config.get('portraitY',50));opacity=float(config['opacity']);blur=float(config['blur'])
    except (KeyError,TypeError,ValueError):raise ValueError('布局设置不正确')
    if not (0<=x<=100 and 0<=y<=100 and 0<=px<=100 and 0<=py<=100 and 0<=opacity<=60 and 0<=blur<=40):raise ValueError('布局设置超出范围')
    if name is not None and (not isinstance(name,str) or not re.fullmatch(r'[a-f0-9]{64}\.(png|jpg|webp|gif|mp4|webm)',name)):
        raise ValueError('背景文件名不正确')
    # Video remains controlled by the existing script.
    image=name and not name.endswith(('.mp4','.webm'))
    background=('url("/fnos-login-theme/media/'+name+'")') if image else 'none'
    size={'cover':'cover','contain':'contain','fill':'100% 100%','repeat':'auto'}[fit]
    repeat='repeat' if fit=='repeat' else 'no-repeat'
    result=(f'.login-form{{position:relative!important;isolation:isolate!important;background-color:{color}!important;'
            f'background-image:{background}!important;background-size:{size}!important;background-position:center!important;background-repeat:{repeat}!important}}'
            f'.login-form:has(input[name="username"]) .gradient-border:has(input[name="username"]){{position:absolute!important;'
            f'left:clamp(min(220px,50%),{x:g}%,max(calc(100% - 220px),50%))!important;'
            f'top:clamp(min(246px,50%),{y:g}%,max(calc(100% - 246px),50%))!important;transform:translate(-50%,-50%)!important;'
            f'background-color:rgba(255,255,255,{opacity/100:g})!important;backdrop-filter:blur({blur:g}px)!important}}'
            f'@media(max-width:639px){{.login-form:has(input[name="username"]) .gradient-border:has(input[name="username"]){{'
            f'left:clamp(min(42.5%,175px),{x:g}%,max(57.5%,calc(100% - 175px)))!important;'
            f'top:clamp(min(219px,50%),{y:g}%,max(calc(100% - 219px),50%))!important}}}}')
    result+=(f'@media (orientation: portrait){{.login-form:has(input[name="username"]) .gradient-border:has(input[name="username"]){{'
             f'left:clamp(min(42.5%,220px),{px:g}%,max(57.5%,calc(100% - 220px)))!important;'
             f'top:clamp(min(246px,50%),{py:g}%,max(calc(100% - 246px),50%))!important}}}}')
    if config.get('logoMode') in ('custom','hidden'):
        result+='html.theme-pending .login-form img[alt="logo"]{visibility:hidden!important}'
    return result
