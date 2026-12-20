import ok
from src.compat.ok_script import install as install_ok_compat
from src.config import config

if __name__ == '__main__':
    config = config
    config['debug'] = True
    install_ok_compat()
    ok = ok.OK(config)
    install_ok_compat(ok, mode='minimal')
    ok.start()
