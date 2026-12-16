if __name__ == "__main__":
    from config import config
    from src.disguise import apply_runtime_disguise
    from ok import OK

    config = config
    config["debug"] = True
    config["gui"] = {
        "type": "web",
        "launch_mode": "pywebview",  # default
    }
    apply_runtime_disguise(config)
    ok = OK(config)
    ok.start()
