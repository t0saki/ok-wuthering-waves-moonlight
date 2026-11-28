import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, create_autospec, patch

import config as app_config_module
from ok import CannotFindException
from ok.core.events import communicate
from ok.device.interaction_methods.pynput import PynputInteraction
from ok.util.config import Config
from ok.util.GlobalConfig import GlobalConfig
from src.globals import Globals, install_moonlight_safeguards
from src.interaction import MoonlightInteraction
from src.moonlight_config import (
    DEFAULT_MOONLIGHT_CONFIG,
    GAME_LANGUAGE_OPTIONS,
    MOONLIGHT_CONFIG_NAME,
    get_moonlight_config,
    is_moonlight_target,
    is_moonlight_windows_config,
    moonlight_config_option,
)
from src.task.AutoCombatTask import AutoCombatTask
from src.task.BaseWWTask import BaseWWTask
from src.task.DailyTask import DailyTask
from src.task.MouseResetTask import MouseResetTask
from src.task.RahaiBlocksTask import RahaiBlocksTask


def _make_moonlight_executor(moonlight_cfg=None, interaction=None, dev_type='windows'):
    cfg_dict = dict(DEFAULT_MOONLIGHT_CONFIG)
    if moonlight_cfg:
        cfg_dict.update(moonlight_cfg)
    hwnd_window = SimpleNamespace(
        exists=True,
        visible=True,
        hwnd=12345,
        hwnd_class='SDL_app',
        exe_names=['Moonlight.exe'],
        exe_full_path=r'C:\Program Files\Moonlight Game Streaming\Moonlight.exe',
        hwnd_title='GPUPVTiny11 - Moonlight',
        bring_to_front=Mock(),
    )
    device_manager = SimpleNamespace(
        hwnd_window=hwnd_window,
        capture_method=Mock(),
        supported_ratio=16 / 9,
        get_preferred_device=Mock(return_value={
            'device': dev_type,
            'exe': 'Moonlight.exe',
            'full_path': r'C:\Program Files\Moonlight Game Streaming\Moonlight.exe',
            'connected': True,
        }),
        stop_hwnd=Mock(),
    )
    global_config = SimpleNamespace(
        get_config=Mock(side_effect=lambda opt: cfg_dict if (
            opt == MOONLIGHT_CONFIG_NAME or opt is moonlight_config_option
        ) else {}),
    )
    executor = SimpleNamespace(
        device_manager=device_manager,
        interaction=interaction,
        global_config=global_config,
        config=app_config_module.config,
        method=SimpleNamespace(width=1920, height=1080),
        frame=MagicMock(),
        debug=False,
        current_task=None,
        submit=Mock(),
        reset_scene=Mock(),
        remove_onetime_task=Mock(),
        _wake_executor=Mock(),
        exit_event=SimpleNamespace(is_set=lambda: False),
        scene=None,
        text_fix={},
    )
    return executor


class TestMoonlightConfigAndAppWiring(unittest.TestCase):

    def test_moonlight_config_defaults_and_dropdown_metadata(self):
        self.assertEqual(MOONLIGHT_CONFIG_NAME, 'Moonlight Config')
        self.assertEqual(DEFAULT_MOONLIGHT_CONFIG, {
            'Game Language': 'zh_CN',
            'Auto Switch Absolute Mouse': True,
            'Restore Relative Mouse On Stop': False,
            'Stream Compression Tolerance': True,
        })
        self.assertTrue(moonlight_config_option.show_at_tab)
        self.assertEqual(
            moonlight_config_option.config_type['Game Language'],
            {'type': 'drop_down', 'options': ['zh_CN', 'zh_TW', 'en_US']},
        )
        self.assertEqual(GAME_LANGUAGE_OPTIONS, ['zh_CN', 'zh_TW', 'en_US'])

    def test_get_moonlight_config_falls_back_when_uninitialized_or_invalid(self):
        with patch('src.moonlight_config.og', SimpleNamespace(global_config=None)):
            self.assertEqual(get_moonlight_config(), DEFAULT_MOONLIGHT_CONFIG)
            self.assertEqual(
                get_moonlight_config({'Game Language': 'invalid_lang', 'Stream Compression Tolerance': False}),
                {
                    'Game Language': 'zh_CN',
                    'Auto Switch Absolute Mouse': True,
                    'Restore Relative Mouse On Stop': False,
                    'Stream Compression Tolerance': False,
                },
            )

    def test_app_config_binds_exclusively_to_moonlight_sdl_window(self):
        cfg = app_config_module.config
        win = cfg['windows']
        self.assertIn(win['exe'], ('Moonlight.exe', ['Moonlight.exe']))
        self.assertEqual(win['hwnd_class'], 'SDL_app')
        self.assertFalse(win['start_exe'])
        self.assertEqual(win['interaction'], [MoonlightInteraction, 'Pynput'])
        self.assertEqual(win['capture_method'], ['BitBlt_RenderFull', 'WGC'])
        self.assertNotIn('WGC_HDR', win['capture_method'])
        self.assertTrue(win['check_auto_hdr'])
        self.assertNotIn('browser', cfg)
        self.assertNotIn('child_session', cfg)
        self.assertNotIn('launch_arguments', win)
        self.assertNotIn('calculate_pc_exe_path', win)
        self.assertNotIn('top_hwnd_class', win)
        self.assertEqual(cfg['gui_title'], 'OK-WW (Moonlight)')
        self.assertIn(moonlight_config_option, cfg['global_configs'])
        self.assertTrue(is_moonlight_windows_config(cfg))

    def test_global_configs_iter_migrates_before_global_config_loads_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy_configs = root / 'legacy' / 'configs'
            target_configs = root / 'target_configs'
            legacy_configs.mkdir(parents=True)
            (legacy_configs / 'Game Hotkey.json').write_text(
                json.dumps({'Echo Key': 'mouse4', 'Resonance Key': 'e'}),
                encoding='utf-8',
            )
            (legacy_configs / 'devices.json').write_text(
                json.dumps({'preferred': 'pc_old', 'interaction': 'PostMessage'}),
                encoding='utf-8',
            )

            previous_folder = Config.config_folder
            try:
                Config.config_folder = str(target_configs)
                app_config_module._migrated_config_folders.clear()
                with patch.object(app_config_module, '_is_test_environment', return_value=False), \
                        patch('src.config_migration.find_host_okww_config_dir', return_value=legacy_configs):
                    gc = GlobalConfig(app_config_module.config['global_configs'])
                    hotkeys = gc.get_config('Game Hotkey')
                    moonlight_cfg = gc.get_config(MOONLIGHT_CONFIG_NAME)

                self.assertEqual(hotkeys['Echo Key'], 'mouse4')
                self.assertEqual(moonlight_cfg['Game Language'], 'zh_CN')
                self.assertFalse((target_configs / 'devices.json').exists())
            finally:
                Config.config_folder = previous_folder


class TestMoonlightTaskAdaptations(unittest.TestCase):

    def test_is_moonlight_distinguishes_moonlight_from_browser_and_image_harness(self):
        ml_exec = _make_moonlight_executor()
        self.assertTrue(is_moonlight_target(
            device_manager=ml_exec.device_manager,
            hwnd_window=ml_exec.device_manager.hwnd_window,
            interaction=ml_exec.interaction,
            app_config=ml_exec.config,
        ))

        browser_exec = _make_moonlight_executor(dev_type='browser')
        self.assertFalse(is_moonlight_target(
            device_manager=browser_exec.device_manager,
            hwnd_window=browser_exec.device_manager.hwnd_window,
            interaction=browser_exec.interaction,
            app_config=browser_exec.config,
        ))

        image_exec = _make_moonlight_executor(dev_type='image')
        self.assertFalse(is_moonlight_target(
            device_manager=image_exec.device_manager,
            hwnd_window=image_exec.device_manager.hwnd_window,
            interaction=image_exec.interaction,
            app_config=image_exec.config,
        ))

    def test_game_lang_uses_configured_moonlight_language_when_window_title_is_moonlight(self):
        for lang, expected_boss in (
            ('zh_CN', '无冠者'),
            ('zh_TW', '無冠者'),
            ('en_US', 'Crownless'),
        ):
            with self.subTest(lang=lang):
                executor = _make_moonlight_executor({'Game Language': lang})
                task = AutoCombatTask(executor, None)
                task.is_browser = lambda: False
                self.assertTrue(task.is_moonlight())
                self.assertEqual(task.hwnd_title, 'GPUPVTiny11 - Moonlight')
                self.assertEqual(task.game_lang, lang)
                self.assertIsNotNone(task.absorb_echo_text())
                self.assertEqual(task.get_revive_search_boss_name(), expected_boss)

    def test_stream_tolerance_respects_moonlight_toggle_while_cloud_disconnect_stays_browser_only(self):
        executor_on = _make_moonlight_executor({'Stream Compression Tolerance': True})
        task_on = AutoCombatTask(executor_on, None)
        task_on.is_browser = lambda: False
        task_on._in_combat = True
        task_on._cloud_health_lost_at = 0

        self.assertTrue(task_on.use_stream_tolerance())
        self.assertEqual(task_on.get_target_names(), ('has_target_cloud', 'no_target_cloud'))

        # Retarget interval uses 0.8s stream interval when Stream Compression Tolerance is True
        task_on.has_target = lambda: False
        task_on.check_health_bar = lambda: False
        task_on.next_frame = lambda: None
        intervals_on = []
        task_on.middle_click = lambda interval=-1, **kwargs: intervals_on.append(interval)
        task_on.target_enemy(wait=True, time_out=0.05)
        self.assertTrue(intervals_on and all(i >= 0.8 for i in intervals_on))

        # Cloud disconnect OCR must NOT run for Moonlight (only browser cloud gaming)
        task_on.ocr = Mock(side_effect=AssertionError('ocr should not be called for cloud disconnect on Moonlight'))
        self.assertIsNone(task_on.find_cloud_disconnect())

        # Turning off Stream Compression Tolerance restores native thresholds & 0.2s retarget
        executor_off = _make_moonlight_executor({'Stream Compression Tolerance': False})
        task_off = AutoCombatTask(executor_off, None)
        task_off.is_browser = lambda: False
        self.assertFalse(task_off.use_stream_tolerance())
        self.assertEqual(task_off.get_target_names(), ('has_target', 'no_target'))

        task_off.has_target = lambda: False
        task_off.check_health_bar = lambda: False
        task_off.next_frame = lambda: None
        intervals_off = []
        task_off.middle_click = lambda interval=-1, **kwargs: intervals_off.append(interval)
        task_off.target_enemy(wait=True, time_out=0.05)
        self.assertTrue(intervals_off and all(abs(i - 0.2) < 1e-6 for i in intervals_off))

    def test_exit_after_task_and_stop_hwnd_are_strictly_blocked_in_moonlight_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp)
            # Simulate a migrated legacy DailyTask.json that had 'Exit After Task': True
            (cfg_dir / 'DailyTask.json').write_text(
                json.dumps({'Exit After Task': True, 'Which to Farm': 'Tacet Suppression'}),
                encoding='utf-8',
            )
            previous_folder = Config.config_folder
            try:
                Config.config_folder = str(cfg_dir)
                executor = _make_moonlight_executor()
                daily = DailyTask(executor, None)
                daily.load_config()

                # 1. Legacy 'Exit After Task': True is stripped and ignored
                self.assertNotIn('Exit After Task', daily.default_config)
                self.assertFalse(daily.config.get('Exit After Task', False))

                # 2. Setting exit_after_task = True is ignored in Moonlight mode
                daily.exit_after_task = True
                self.assertFalse(daily.exit_after_task)

                # 3. Even if mutated in dict before disable(), disable() scrubs it before TaskExecutor checks
                dict.__setitem__(daily.config, 'Exit After Task', True)
                daily.disable()
                self.assertFalse(daily.config.get('Exit After Task', False))
                self.assertFalse(daily.exit_after_task)

                # 4. Login timeout in ensure_main never emits communicate.quit.emit in Moonlight mode
                executor.current_task = daily
                with patch('src.task.BaseWWTask.og', SimpleNamespace(my_app=SimpleNamespace(logged_in=False))):
                    def fail_login(*args, **kwargs):
                        daily.login_screen_visible = True
                        return False

                    daily.wait_until = Mock(side_effect=fail_login)
                    daily.tr = lambda s: s
                    with self.assertRaises(CannotFindException):
                        daily.ensure_main()
                executor.submit.assert_not_called()

                # 5. Globals safeguard blocks device_manager.stop_hwnd from killing Moonlight.exe
                raw_stop = Mock()
                executor.device_manager.stop_hwnd = raw_stop
                with patch('src.globals.og', SimpleNamespace(
                    device_manager=executor.device_manager,
                    executor=executor,
                    config=app_config_module.config,
                )):
                    Globals(exit_event=None)
                    executor.device_manager.stop_hwnd()
                raw_stop.assert_not_called()
            finally:
                Config.config_folder = previous_folder

    def test_wait_login_update_restart_skips_host_start_device_in_moonlight_mode(self):
        executor = _make_moonlight_executor()
        task = AutoCombatTask(executor, None)
        task.in_team_and_world = lambda: False
        task.handle_monthly_card = lambda: False
        task.find_one = lambda *args, **kwargs: None
        task.ocr = lambda log=False: [SimpleNamespace(name='游戏即将重启'), SimpleNamespace(name='确认')]
        task.find_boxes = lambda texts, boundary=None, match=None: (
            [texts[0]] if match and not isinstance(match[0], str) else (
                [texts[1]] if match == ['确认', '確認'] else None
            )
        )
        task.click = Mock()
        task.sleep = Mock()
        task.tr = lambda s: s
        task.log_info = Mock()
        task.start_device = Mock()

        with patch('src.task.BaseWWTask.og', SimpleNamespace(my_app=SimpleNamespace(logged_in=False))):
            self.assertFalse(BaseWWTask.wait_login(task))
        task.start_device.assert_not_called()

    def test_mouse_reset_task_is_disabled_in_moonlight_mode(self):
        executor = _make_moonlight_executor()
        task = MouseResetTask(executor, None)
        task._enabled = True
        task.is_browser = lambda: False
        task._handler = SimpleNamespace(post=Mock())

        with patch.dict('sys.modules', {'win32api': None}):
            task.run()
            task.mouse_reset()

        task.handler.post.assert_not_called()

    def test_rahai_blocks_reuses_moonlight_interaction_instead_of_raw_pynput(self):
        executor = _make_moonlight_executor()
        moonlight_interaction = MoonlightInteraction(
            executor.device_manager.capture_method,
            executor.device_manager.hwnd_window,
        )
        moonlight_interaction.clickable = Mock(return_value=True)
        executor.interaction = moonlight_interaction

        task = RahaiBlocksTask(executor, None)
        task.next_frame = Mock()
        task.wait_until = Mock(return_value=[('Stage 1', SimpleNamespace(name='已完成 2/2', x=100))])
        task._first_page = Mock(side_effect=lambda inter, stages: stages)
        task._scroll_stages = Mock(return_value=([], False))
        task.log_info = Mock()

        with patch('src.task.RahaiBlocksTask.canonical_frame', return_value=object()), \
                patch.object(PynputInteraction, '__init__', side_effect=AssertionError('raw PynputInteraction should not be constructed')):
            task.run()

        self.assertEqual(task._first_page.call_count, 2)
        self.assertTrue(all(c.args[0] is moonlight_interaction for c in task._first_page.call_args_list))

    def test_base_ww_task_click_moves_cursor_for_2d_coords_but_not_default_3d_attack(self):
        executor = _make_moonlight_executor()
        interaction = Mock()
        executor.interaction = interaction
        executor.method = SimpleNamespace(width=1920, height=1080)
        executor.device_manager.supported_ratio = 16 / 9

        task = AutoCombatTask(executor, None)

        # 3D combat attack click() with no coordinates -> move=False, center coords
        task.click()
        interaction.click.assert_called_once_with(
            960, 540, move_back=False, name=None, move=False, down_time=0.01, key='left',
        )

        # 2D UI relative click(0.13, 0.14) -> move=True, down_time=0.2
        interaction.click.reset_mock()
        task.click(0.13, 0.14)
        interaction.click.assert_called_once_with(
            int(1920 * 0.13), int(1080 * 0.14), move_back=False, name=None, move=True, down_time=0.2, key='left',
        )

        # 2D UI pixel click(300, 400) -> move=True, down_time=0.2
        interaction.click.reset_mock()
        task.click(300, 400)
        interaction.click.assert_called_once_with(
            300, 400, move_back=False, name=None, move=True, down_time=0.2, key='left',
        )

    def test_autospec_combat_check_and_null_app_tr_remain_safe(self):
        from src.combat.CombatCheck import _is_stream_tolerant
        from src.task.BaseCombatTask import BaseCombatTask

        checker = create_autospec(BaseCombatTask, instance=True)
        checker.is_browser = lambda: False
        self.assertFalse(_is_stream_tolerant(checker))

        bare_task = AutoCombatTask.__new__(AutoCombatTask)
        self.assertEqual(bare_task.tr('Abyss start prompt disappeared, force enter combat'),
                         'Abyss start prompt disappeared, force enter combat')

    def test_base_ww_task_init_scrubs_browser_hijack_state(self):
        executor = _make_moonlight_executor()
        executor.device_manager.browser_config = {'url': 'https://mc.kurogames.com/cloud/#/'}
        executor.device_manager.device_dict = {
            'browser': {'imei': 'browser', 'device': 'browser'},
            'pc': {'imei': 'pc', 'device': 'windows'},
        }
        executor.device_manager.config = {'preferred': 'browser', 'capture': 'browser'}
        executor.device_manager.do_refresh = Mock()
        executor.device_manager.do_start = Mock()

        DailyTask(executor, None)

        self.assertIsNone(executor.device_manager.browser_config)
        self.assertNotIn('browser', executor.device_manager.device_dict)
        self.assertEqual(executor.device_manager.config['preferred'], 'pc')
        self.assertEqual(executor.device_manager.config['capture'], 'windows')
        executor.device_manager.do_refresh.assert_called_once_with(True)
        executor.device_manager.do_start.assert_called_once_with(notify=False)

    def test_moonlight_auto_reconnect_spawns_stream_and_wraps_check_device_error(self):
        from src import moonlight_reconnect

        hwnd_window = SimpleNamespace(
            hwnd_class='SDL_app',
            exe_full_path=r'C:\Program Files\Moonlight Game Streaming\Moonlight.exe',
            exists=False,
            do_update_window_size=Mock(),
        )
        open_states = iter([False, False, True])

        with patch.object(moonlight_reconnect, 'is_sdl_stream_open', side_effect=lambda *_: next(open_states)), \
                patch.object(moonlight_reconnect, 'find_moonlight_exe', return_value=r'C:\Moonlight\Moonlight.exe'), \
                patch.object(moonlight_reconnect, 'dismiss_moonlight_disconnect_dialog', return_value=True) as dismiss_mock, \
                patch.object(moonlight_reconnect, 'resolve_moonlight_host_and_app', return_value=('GPUPVTiny11', 'Desktop')), \
                patch.object(moonlight_reconnect.subprocess, 'Popen') as popen_mock, \
                patch.object(moonlight_reconnect.time, 'sleep'):
            ok = moonlight_reconnect.ensure_moonlight_stream_connected(hwnd_window=hwnd_window, timeout=5.0)

        self.assertTrue(ok)
        dismiss_mock.assert_called_once()
        popen_mock.assert_called_once()
        self.assertEqual(popen_mock.call_args.args[0], [r'C:\Moonlight\Moonlight.exe', 'stream', 'GPUPVTiny11', 'Desktop'])
        hwnd_window.do_update_window_size.assert_called_once()

        # Verify StartController.check_device_error wrapper triggers auto-reconnect when SDL_app is missing
        executor = _make_moonlight_executor()
        executor.device_manager.do_refresh = Mock()
        executor.device_manager.do_start = Mock()
        controller = SimpleNamespace(
            config=app_config_module.config,
            check_device_error=Mock(return_value=None),
        )
        with patch('src.globals.og', SimpleNamespace(
            device_manager=executor.device_manager,
            executor=executor,
            config=app_config_module.config,
        )), \
                patch('src.globals.is_sdl_stream_open', return_value=False), \
                patch('src.globals.ensure_moonlight_stream_connected', return_value=True) as reconnect_mock:
            install_moonlight_safeguards(
                device_manager=executor.device_manager,
                executor=executor,
                app_config=app_config_module.config,
                start_controller=controller,
            )
            self.assertIsNone(controller.check_device_error())

        reconnect_mock.assert_called_once_with(hwnd_window=executor.device_manager.hwnd_window, timeout=18.0)
        executor.device_manager.do_refresh.assert_called_once_with(True)
        executor.device_manager.do_start.assert_called_once_with(False)


if __name__ == '__main__':
    unittest.main()
