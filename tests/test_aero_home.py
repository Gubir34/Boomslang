"""The Aero home screen and the theme choice.

As in test_browser_screen.py the methods are cut out of rinkhals-ui.py with
ast and run against stand-in widgets, because the file can't be imported
without LVGL. This checks what the code does (which widgets, where, what a
tap leads to, what happens when building fails); it can not check how the
screen looks.
"""
import ast
import importlib.util
import logging
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

UI = Path(__file__).resolve().parents[1] / 'files/3-rinkhals/opt/rinkhals/ui'
sys.path.insert(0, str(UI))
import home_tools  # noqa: E402

SOURCE = (UI / 'rinkhals-ui.py').read_text(encoding='utf-8')
TREE = ast.parse(SOURCE)
APP = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'RinkhalsUiApp')

WANTED = ('layout', 'layout_aero_home', 'home_show_link', 'home_show_update', 'home_power', 'home_tick_clock',
          'home_refresh', 'choose_theme', 'choose_mode', 'home_clear', 'aero_glass', 'aero_light', 'aero_orb',
          'home_glyph', 'home_ink', 'home_ink_off', 'print_entry', 'confirm_stop')


def load_class(lv, lvr):
    wanted = []
    for node in APP.body:
        if isinstance(node, ast.FunctionDef) and node.name in WANTED:
            wanted.append(ast.get_source_segment(SOURCE, node))
        elif isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '').startswith('AERO_'):
            wanted.append(ast.get_source_segment(SOURCE, node))
    code = 'class AeroApp(Base):\n' + '\n'.join('    ' + line for chunk in wanted for line in chunk.split('\n')) + '\n'

    class Base:
        def layout(self):
            pass

    namespace = {
        'Base': Base, 'lv': lv, 'lvr': lvr, 'logging': logging, 'time': time, 'home_tools': home_tools,
        'liquid_layout': mock.MagicMock(), 'liquid_ui': mock.MagicMock(),
        'ASSETS_PATH': '/assets', 'RINKHALS_VERSION': '2611-4-alpha',
        'display_version': lambda v: '2611 4 Alpha', 'ellipsis': lambda t, n: t,
        'printer_ip': lambda: '192.168.1.5', 'run_async': mock.MagicMock(name='run_async'), 'reader': mock.MagicMock(),
        'printing_now': mock.MagicMock(name='printing_now', return_value=''),
    }
    exec(compile(code, 'rinkhals-ui-aero', 'exec'), namespace)
    namespace['AeroApp'].namespace = namespace
    return namespace['AeroApp']


class AeroHomeTests(unittest.TestCase):
    def setUp(self):
        self.lv, self.lvr = mock.MagicMock(name='lv'), mock.MagicMock(name='lvr')
        self.lvr.light.return_value = False
        self.App = load_class(self.lv, self.lvr)
        self.tmp = tempfile.TemporaryDirectory()
        home_tools.THEME_FILE = os.path.join(self.tmp.name, 'ui-theme')
        home_tools.MODE_FILE = os.path.join(self.tmp.name, 'ui-mode')
        home_tools.CLASSIC_UI_FLAG = os.path.join(self.tmp.name, 'classic-ui')
        self.app = self.App()
        self.app.screen_info = mock.Mock(width=800, height=480)
        self.app.screen_main = mock.MagicMock(name='screen_main')
        self.app.screen_current = None
        self.app.screen_composition = None
        self.app.screen_advanced, self.app.screen_store = object(), object()
        self.app.screen_apps, self.app.screen_ota = object(), object()
        self.app.show_screen = mock.MagicMock()
        self.app.show_text_dialog = mock.MagicMock()
        self.app.show_qr_dialog = mock.MagicMock()
        self.app.show_selection_dialog = mock.MagicMock()
        self.app.browser_show = mock.MagicMock()
        self.app.quit = mock.MagicMock()
        self.app.restart_rinkhals = self.app.reboot_printer = self.app.stop_rinkhals = mock.MagicMock()
        self.app.layout_classic_home = mock.MagicMock()
        self.app.layout_liquid_home = mock.MagicMock()
        self.app.layout_async = mock.MagicMock()
        self.app.modal_selection = object()

    def tearDown(self):
        self.tmp.cleanup()
        home_tools.THEME_FILE = '/useremain/rinkhals/.ui-theme'
        home_tools.CLASSIC_UI_FLAG = '/useremain/rinkhals/.classic-ui'
        home_tools.MODE_FILE = '/useremain/rinkhals/.ui-mode'

    def orb_taps(self):
        """The handlers of the six orbs, in the order they were created, and the back button's."""
        calls = self.lvr.button_icon.return_value.add_event_cb.call_args_list
        return [c.args[0] for c in calls]

    # --- which look is used ----------------------------------------------------------
    def test_aero_is_used_by_default_on_an_800x480_screen(self):
        self.app.layout()
        self.assertEqual(self.app.home_theme, 'aero')
        self.app.layout_classic_home.assert_not_called()
        self.app.show_screen.assert_called_with(self.app.screen_main)

    def test_other_screens_and_the_classic_choice_use_classic(self):
        self.app.screen_info = mock.Mock(width=480, height=272)
        self.app.layout()
        self.assertEqual(self.app.home_theme, 'classic')
        self.app.layout_classic_home.assert_called_once()

        self.app.layout_classic_home.reset_mock()
        self.app.screen_info = mock.Mock(width=800, height=480)
        home_tools.set_theme('classic')
        self.app.layout()
        self.assertEqual(self.app.home_theme, 'classic')
        self.app.layout_classic_home.assert_called_once()

    def test_liquid_plastic_is_used_when_it_was_chosen(self):
        home_tools.set_theme('liquid')
        self.app.layout()
        self.assertEqual(self.app.home_theme, 'liquid')
        self.app.layout_liquid_home.assert_called_once()
        self.app.layout_classic_home.assert_not_called()

    def test_a_liquid_home_that_fails_to_build_falls_back_to_classic(self):
        home_tools.set_theme('liquid')
        self.app.layout_liquid_home.side_effect = RuntimeError('the picture could not be loaded')
        with self.assertLogs(level='ERROR'):
            self.app.layout()
        self.assertEqual(self.app.home_theme, 'classic')
        self.app.screen_main.clean.assert_called_once()
        self.app.layout_classic_home.assert_called_once()

    def test_liquid_plastic_on_a_screen_it_is_not_drawn_for_is_classic(self):
        home_tools.set_theme('liquid')
        self.app.screen_info = mock.Mock(width=480, height=272)
        self.app.layout()
        self.assertEqual(self.app.home_theme, 'classic')
        self.app.layout_liquid_home.assert_not_called()

    def test_a_home_that_fails_to_build_falls_back_to_classic(self):
        self.lvr.image.side_effect = RuntimeError('wallpaper could not be loaded')
        with self.assertLogs(level='ERROR'):
            self.app.layout()
        self.assertEqual(self.app.home_theme, 'classic')
        self.app.screen_main.clean.assert_called_once()        # what Aero had added is removed first
        self.app.layout_classic_home.assert_called_once()
        self.app.show_screen.assert_called_with(self.app.screen_main)

    # --- what it shows ------------------------------------------------------------------
    def test_the_taskbar_has_six_orbs_in_the_mockups_places(self):
        self.app.layout()
        orb = self.lvr.button_icon.return_value
        positions = [c.args for c in orb.set_pos.call_args_list]
        self.assertEqual([p for p in positions if p[1] == 408], [(14, 408), (88, 408), (162, 408), (236, 408), (310, 408), (384, 408)])
        sizes = [c.args for c in orb.set_size.call_args_list]
        self.assertEqual(sizes.count((60, 60)), 7)              # six orbs and the back button
        glyphs = [c.args[0] for c in orb.set_text.call_args_list]
        # settings, local_mall, widgets, qr_code_2, search, power, undo: the Aero mockup's icons
        self.assertEqual(glyphs, ['\ue8b8', '\ue54c', '\ue1bd', '\ue00a', '', '\ue8ac', '\ue166'])   # LemSearch: an image

    def test_the_taskbar_parts_share_one_vertical_centre(self):
        # The bar is 396..480 (centre 438). The orbs and the clock are 60 tall, so
        # their top is 438 - 30. One part sitting lower than the others looked off-centre.
        self.app.layout()
        self.assertEqual(self.lvr.panel.return_value.set_size.call_args_list.count(mock.call(800, 84)), 1)
        orb_tops = {p.args[1] for p in self.lvr.button_icon.return_value.set_pos.call_args_list if p.args[1] > 300}
        clock_tops = {p.args[1] for p in self.lvr.panel.return_value.set_pos.call_args_list if p.args[1] in (408, 410)}
        self.assertEqual(orb_tops, {408})
        self.assertEqual(clock_tops, {408})
        self.assertEqual(396 + 84 // 2, 408 + 60 // 2)

    def test_every_orb_leads_where_its_icon_says(self):
        self.app.layout()
        settings, store, apps, portal, search, power, back = self.orb_taps()
        settings(None); self.app.show_screen.assert_called_with(self.app.screen_advanced)
        store(None); self.app.show_screen.assert_called_with(self.app.screen_store)
        apps(None); self.app.show_screen.assert_called_with(self.app.screen_apps)
        portal(None)
        self.assertEqual(self.app.show_qr_dialog.call_args.args[0], 'http://192.168.1.5:8090')
        search(None); self.app.browser_show.assert_called_once()
        power(None); self.app.show_selection_dialog.assert_called_once()
        back(None); self.app.quit.assert_called_once()

    def ask(self, chosen, option, printing=''):
        """Choose a power option and run the check that runs off the screen's thread."""
        ns = self.App.namespace
        ns['printing_now'].return_value = printing
        ns['run_async'].reset_mock()
        self.app.show_text_dialog.reset_mock()
        chosen(option)
        ns['run_async'].call_args.args[0]()
        return self.app.show_text_dialog.call_args

    def test_the_power_orb_asks_before_each_action(self):
        self.app.layout()
        self.orb_taps()[5](None)
        options, chosen = self.app.show_selection_dialog.call_args.args
        self.assertEqual(options, ['Restart Boomslang', 'Reboot printer', 'Switch to stock'])
        for option, action in zip(options, (self.app.restart_rinkhals, self.app.reboot_printer, self.app.stop_rinkhals)):
            asked = self.ask(chosen, option)
            self.assertEqual(asked.kwargs['callback'], action)   # confirmed first, then done
            self.assertNotIn('Careful', asked.args[0])
            action.assert_not_called()

    def test_during_a_print_the_question_warns_that_it_stops_the_print(self):
        # each of these stops gklib, and the print with it
        self.app.layout()
        self.orb_taps()[5](None)
        options, chosen = self.app.show_selection_dialog.call_args.args
        for option in options:
            asked = self.ask(chosen, option, printing='the printer is printing')
            self.assertIn('Careful: the printer is printing', asked.args[0])
            self.assertIn('stops the print', asked.args[0])
            self.assertEqual(asked.kwargs['action'], 'Stop it anyway')

    def test_the_power_orb_before_the_background_build_says_so(self):
        self.app.modal_selection = None
        self.app.home_power()
        self.app.show_selection_dialog.assert_not_called()
        self.assertIn('loading', self.app.show_text_dialog.call_args.args[0])

    def test_the_web_portal_orb_without_a_network_says_so(self):
        self.app.layout()
        with mock.patch.dict(self.App.home_show_link.__globals__, {'printer_ip': lambda: None}):
            self.orb_taps()[3](None)
        self.app.show_qr_dialog.assert_not_called()
        self.assertIn('no network', self.app.show_text_dialog.call_args.args[0])

    def test_the_update_pill_and_badge_appear_with_a_newer_release(self):
        self.app.layout()
        pill, badge = self.app.home_pill, self.app.home_badge
        self.assertIn(mock.call(self.lv.OBJ_FLAG.HIDDEN), pill.add_flag.call_args_list)     # hidden to begin with
        self.assertIn(mock.call(self.lv.OBJ_FLAG.HIDDEN), badge.add_flag.call_args_list)
        shown = mock.call(self.lv.OBJ_FLAG.HIDDEN)
        self.assertNotIn(shown, pill.remove_flag.call_args_list)       # nothing is shown before an update is found
        self.assertNotIn(shown, badge.remove_flag.call_args_list)
        self.app.home_show_update(mock.Mock(version='2611-5-alpha'))
        self.assertIn(shown, pill.remove_flag.call_args_list)
        self.assertIn(shown, badge.remove_flag.call_args_list)
        # and the pill opens the Updates screen
        tap = [c.args[0] for c in pill.add_event_cb.call_args_list][-1]
        tap(None)
        self.app.show_screen.assert_called_with(self.app.screen_ota)

    def test_the_clock_shows_hours_minutes_and_the_date(self):
        self.app.layout()
        moment = time.struct_time((2026, 11, 11, 19, 9, 30, 2, 315, 0))
        with mock.patch.object(time, 'localtime', return_value=moment):
            self.app.home_tick_clock()
        self.app.home_label_time.set_text.assert_called_with('19:09')
        self.app.home_label_date.set_text.assert_called_with('11 Nov')

    def test_the_wifi_icon_dims_without_a_network(self):
        self.app.layout()
        with mock.patch.dict(self.App.home_refresh.__globals__, {'printer_ip': lambda: None}):
            self.app.home_refresh()
        dim = self.lv.color_make.call_args_list
        self.assertIn(mock.call(120, 140, 120), dim)

    # --- Settings > Look ---------------------------------------------------------------------
    def choose(self, option):
        self.app.choose_theme()
        options, chosen = self.app.show_selection_dialog.call_args.args
        self.assertEqual(options, ['Classic', 'Aero', 'Liquid Plastic'])
        chosen(option)

    def test_choosing_a_look_is_saved_and_closes_boomslang(self):
        self.app.home_theme = 'aero'
        self.choose('Liquid Plastic')
        self.assertEqual(home_tools.theme_for(800, 480), 'liquid')
        message = self.app.show_text_dialog.call_args
        self.assertIn('Liquid Plastic', message.args[0])
        self.assertEqual(message.kwargs['callback'], self.app.quit)
        self.app.quit.assert_not_called()                                         # only after the message is read

        self.choose('Classic')
        self.assertEqual(home_tools.theme_for(800, 480), 'classic')
        self.app.home_theme = 'classic'              # Boomslang was opened again: it now shows the look that was chosen
        self.choose('Aero')
        self.assertEqual(home_tools.theme_for(800, 480), 'aero')

    def test_choosing_the_look_that_is_already_used_does_nothing(self):
        self.app.home_theme = 'aero'
        self.choose('Aero')
        self.app.show_text_dialog.assert_not_called()
        self.assertFalse(os.path.exists(home_tools.THEME_FILE))

    def test_a_look_that_cannot_be_saved_changes_nothing(self):
        self.app.home_theme = 'aero'
        with mock.patch.object(home_tools, 'set_theme', side_effect=OSError('read-only')), self.assertLogs(level='ERROR'):
            self.choose('Classic')
        self.assertIn('Nothing was changed', self.app.show_text_dialog.call_args.args[0])
        self.assertNotIn('callback', self.app.show_text_dialog.call_args.kwargs)

    def test_choosing_before_the_background_build_says_so(self):
        self.app.modal_selection = None
        self.app.choose_theme()
        self.app.show_selection_dialog.assert_not_called()
        self.assertIn('loading', self.app.show_text_dialog.call_args.args[0])

    # --- print screens (off by default) ---------------------------------------------------

    def test_the_status_line_opens_the_print_screen_only_when_turned_on(self):
        self.app.layout_aero_home()
        self.lvr.subtitle.return_value.add_flag.assert_not_called()
        self.app.print_screens = True
        self.app.screen_print = object()
        self.lvr.reset_mock()
        self.app.layout_aero_home()
        status = self.lvr.subtitle.return_value
        status.add_flag.assert_any_call(self.lv.OBJ_FLAG.CLICKABLE)
        tap = status.add_event_cb.call_args.args[0]
        tap(None)
        self.app.show_screen.assert_called_with(self.app.screen_print)

    # --- dark or light -----------------------------------------------------------------

    def wallpaper(self):
        return [c.args[0] for c in self.lvr.image.return_value.set_src.call_args_list][0]

    def test_the_mode_is_read_and_set_before_anything_is_styled(self):
        home_tools.set_mode('light')
        self.app.layout()
        self.lvr.set_mode.assert_called_once_with('light')
        self.assertEqual(self.app.ui_mode, 'light')

    def test_dark_and_light_have_their_own_wallpaper_and_ink(self):
        self.app.layout_aero_home()
        self.assertEqual(self.wallpaper(), '/assets/aero-wallpaper.bin')
        self.assertEqual(self.app.home_ink(), (242, 248, 238))
        self.lvr.reset_mock()
        self.lvr.light.return_value = True
        self.app.layout_aero_home()
        self.assertEqual(self.wallpaper(), '/assets/aero-wallpaper-light.bin')
        self.assertEqual(self.app.home_ink(), (24, 56, 30))
        for name in ('aero-wallpaper.bin', 'aero-wallpaper-light.bin'):
            self.assertTrue((UI / 'assets' / name).is_file(), name)

    def choose_mode(self, option):
        self.app.choose_mode()
        options, chosen = self.app.show_selection_dialog.call_args.args
        self.assertEqual(options, ['Dark', 'Light'])
        chosen(option)

    def test_choosing_a_mode_is_saved_and_closes_boomslang(self):
        self.app.ui_mode = 'dark'
        self.choose_mode('Light')
        self.assertEqual(home_tools.mode(), 'light')
        message = self.app.show_text_dialog.call_args
        self.assertIn('Light mode', message.args[0])
        self.assertEqual(message.kwargs['callback'], self.app.quit)

    def test_choosing_the_mode_already_used_or_one_that_cannot_be_saved(self):
        self.app.ui_mode = 'dark'
        self.choose_mode('Dark')
        self.app.show_text_dialog.assert_not_called()
        self.assertFalse(os.path.exists(home_tools.MODE_FILE))
        with mock.patch.object(home_tools, 'set_mode', side_effect=OSError('read-only')), self.assertLogs(level='ERROR'):
            self.choose_mode('Light')
        self.assertIn('Nothing was changed', self.app.show_text_dialog.call_args.args[0])


class StartupTests(unittest.TestCase):
    """The home screen must not wait for the other screens to be built."""

    def region(self):
        start = SOURCE.index('    def layout_async(self):')
        return SOURCE[start:SOURCE.index('    def show_screen(self, screen):', start)]

    def test_every_background_screen_is_built_in_its_own_step(self):
        region = self.region()
        self.assertNotIn('with lvr.lock():', region, 'a screen is built under the lock without a pause in front of it')
        self.assertGreaterEqual(region.count('with self.build_step():'), 10)

    def test_the_background_build_waits_for_the_first_frame(self):
        body = self.region().split('\n', 12)
        waits = [i for i, line in enumerate(body) if 'self.first_frame.wait(' in line]
        builds = [i for i, line in enumerate(body) if 'with self.build_step():' in line]
        self.assertTrue(waits and (not builds or waits[0] < builds[0]))

    def test_the_main_loop_announces_the_first_frame(self):
        common = (UI / 'common.py').read_text(encoding='utf-8')
        loop = common[common.index('def loop():'):common.index('if USING_SIMULATOR:\n            loop()')]
        self.assertLess(loop.index('lv.timer_handler()'), loop.index('self.first_frame.set()'))

    def test_a_screen_that_is_not_built_yet_is_explained_not_ignored(self):
        self.assertIn("self.show_text_dialog('Still loading,", SOURCE)


if __name__ == '__main__':
    unittest.main()
