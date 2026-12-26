"""Named provider selection. Parse locally, never echo key material."""
from pathlib import Path
import os
import shutil
import sys
import tomllib

from . import providers
from .engineering import require

TEMPLATE = Path(__file__).with_name('profiles.toml')


def location(path=None):
    return Path(path or os.getenv('AURA_CONFIG') or '~/.config/aura/providers.toml').expanduser()


def initialise(path=None):
    target = location(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as f:
        f.write(TEMPLATE.read_bytes())
    return {'created':str(target),'next':'Select a profile and an installed or authorised model.'}


def selected(path=None, name=None, model=None):
    source = location(path)
    require(source.is_file(),'missing provider configuration. Run aura init-config first.')
    try:
        settings = tomllib.loads(source.read_text(encoding='utf-8'))
    except (tomllib.TOMLDecodeError, UnicodeError):
        raise ValueError('invalid provider TOML, check the example configuration') from None
    require(settings.keys() <= {'default','profiles'} and isinstance(settings.get('profiles'),dict),
            'use default and [profiles.NAME] entries')
    profiles = settings['profiles']
    if name is None:
        name = os.getenv('AURA_PROFILE', settings.get('default'))
    require(isinstance(name,str) and name.strip() and name in profiles,'select an existing profile with --profile')
    profile = profiles[name]
    require(isinstance(profile,dict),'expected [profiles.NAME] table')
    if model is not None:
        profile['model'] = model
    providers.validate(profile)
    require(not profile['model'].startswith('choose-your-'),
            'select your provider model with --model or edit the template')
    require('example.invalid/' not in profile.get('endpoint',''),
            'replace the example provider URL with the full endpoint')
    return name, profile


def doctor(path=None, name=None, model=None):
    label, profile = selected(path,name,model)
    key = profile.get('key_env')
    key_set = bool(os.getenv(key,'').strip()) if key else None
    toolchain = {name:bool(shutil.which(name)) for name in ('make','cc','gcc','clang','ollama')}
    return dict(python=sys.version.split()[0],profile=label,kind=profile['kind'],
                model=profile['model'],config='VALID',key_configured=key_set,
                key_env=key,
                tools_on_path=toolchain, provider_connection='NOT_TESTED',
                model_execution='NOT_TESTED', adapter_import='NOT_TESTED')
