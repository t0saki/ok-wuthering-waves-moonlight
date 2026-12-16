if __name__ == '__main__':
    from config import config
    from src.disguise import apply_runtime_disguise
    from ok import OK

    config = config
    config['debug'] = True
    # config['click_screenshots_folder'] = "click_screenshots"  # debug用 点击后截图文件夹]
    apply_runtime_disguise(config)
    ok = OK(config)
    ok.start()
