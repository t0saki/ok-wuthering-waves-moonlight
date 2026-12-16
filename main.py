if __name__ == '__main__':
    import logging
    import pyappify

    # Older CMD-only updaters write only inside data/apps/ok-ww.
    if hasattr(pyappify, 'install_portable_launcher') and pyappify.is_package_install():
        try:
            pyappify.install_portable_launcher()
        except (OSError, RuntimeError, ValueError) as error:
            logging.warning("Unable to install the portable launcher. The CMD still works. %s", error)

    from config import config
    from src.disguise import apply_runtime_disguise
    from ok import OK

<<<<<<< HEAD
    config = config
    apply_runtime_disguise(config)
=======
>>>>>>> v3.8.31
    ok = OK(config)
    ok.start()
