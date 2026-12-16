if __name__ == '__main__':
    from config import config
    from src.disguise import apply_runtime_disguise
    from ok import OK

    config = config
    apply_runtime_disguise(config)
    ok = OK(config)
    ok.start()
