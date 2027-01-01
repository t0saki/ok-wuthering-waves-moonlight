if __name__ == '__main__':
    import sys

    if sys.platform == 'darwin':
        from src.macos_entry import main
        sys.exit(main())

    import logging
    import pyappify

    # Older CMD-only updaters write only inside data/apps/<app>.
    if hasattr(pyappify, 'install_portable_launcher') and pyappify.is_package_install():
        try:
            pyappify.install_portable_launcher()
        except (OSError, RuntimeError, ValueError) as error:
            logging.warning("Unable to install the portable launcher. The CMD still works. %s", error)

    from config import config
    from src.disguise import apply_runtime_disguise
    from ok import OK

    apply_runtime_disguise(config)
    ok = OK(config)
    ok.start()
