from src.char.BaseChar import BaseChar, SwitchPriority, forte_white_color

class Linnai(BaseChar):
    RES_CHECK_THRESHOLD = 0.6
    INTRO_RES_WAIT = 1.0
    AEMEATH_INTRO_RES_WAIT = 1.6
    # [team] 云端: 重击松手后动作条变化有串流延迟, 等"加速状态"出现的时间由 1.0 放宽到这个值 (秒)
    CLOUD_INTRO_RES_WAIT = 1.6
    # [team] 云端: 等回路攒满再蓄力的时间由 2 秒放宽到这个值 (秒)
    CLOUD_FORTE_FULL_WAIT = 2.5
    # [team] 云端: 回路图标/回路白条单帧读不到时的复核时间 (秒), 复核期间不点击不跳
    CLOUD_FORTE_CONFIRM = 0.15
    # [team] 切人前协奏已达到 CON_TOP_UP_MIN (比例) 但未满时, 再普攻补协奏, 最长 CON_TOP_UP_TIME 秒
    CON_TOP_UP_MIN = 0.7
    CON_TOP_UP_TIME = 1.5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_heavy = 0

    def do_perform(self):
        if self.has_intro and self.check_res():
            self.continues_normal_attack(1.33)
        else:
            self.charge_heavy()
        if self.liberation_available():
            self.click_liberation()
        # [team] 琳奈满协奏的延奏+变奏是绯雪整段爆发的前提: 协奏只差一点时再普攻补满 (最多 CON_TOP_UP_TIME 秒), 差得多就不拖直接切
        if not self.is_con_full() and self.get_current_con() >= self.CON_TOP_UP_MIN:
            self.continues_normal_attack(self.CON_TOP_UP_TIME, until_con_full=True)
        return self.switch_next_char()

    def charge_heavy(self):
        """攒满回路后蓄力重击; 攒满即放, 放完接 perform_under_intro。

        无论是否协奏入场都执行: Mornye 不满协奏切来时(has_intro=False)也要蓄力, 故不再用 has_intro 门控.
        """
        self.continues_normal_attack(1)
        self.click_echo(time_out=0)
        if not self.is_con_full():
            self.click_liberation()
        if not self.is_mouse_forte_full():
            self.click_resonance()
        # [team] 云端: 画面有延迟, 等回路攒满的时间略放宽; PC 仍是 2 秒
        self.task.wait_until(self.is_mouse_forte_full, post_action=self.click,
                             time_out=self.CLOUD_FORTE_FULL_WAIT if self.task.is_browser() else 2)
        self.task.mouse_down()
        # [team] 云端: 回路图标单帧漏检会提前松开蓄力, 整套加速连招就没了; 松手前先复核 (PC 仍为单帧)
        if self.task.wait_until(lambda: not self.cloud_confirm(self.is_mouse_forte_full), time_out=5):
            self.task.mouse_up()
            self.sleep(0.4)
            self.perform_under_intro()
        else:
            self.task.mouse_up()
            
    def perform_under_intro(self):
        if not self.wait_for_accelerate_ready():
            self.logger.debug(f'Linnai fails entering accelerate mode!')
            return False
        self.task.wait_until(lambda: self.is_color_full() or self.is_con_full(), post_action=self.click,
                                     time_out=1)
        # [team] 云端: 回路白条单帧读不到就停跳接 E 的话容易停早; 先复核 CLOUD_FORTE_CONFIRM 秒再接 E (PC 仍为单帧)。
        # [team] 代价: 白条真的清空后 E 会比内置晚约 0.15~0.25 秒, 那时角色已在下落; 云端若出现踢击变成地面 E, 调小 CLOUD_FORTE_CONFIRM
        if self.task.wait_until(lambda: not self.cloud_confirm(self.is_forte_full),
             post_action=self.task.jump, time_out=3):
        
            if self.task.wait_until(lambda: self.click_resonance()[0],
             post_action=self.click, time_out=2):
                self.wait_after_resonance_kick()
                second_kick = False

                def click_second_resonance():
                    nonlocal second_kick
                    if self.is_con_full():
                        return True
                    second_kick = self.click_resonance()[0]
                    return second_kick

                self.task.wait_until(click_second_resonance, post_action=self.click, time_out=3)
                if second_kick:
                    self.wait_after_resonance_kick()
        if not self.is_con_full() and self.click_liberation():
            self.task.wait_until(self.is_con_full, post_action=self.click_with_interval, time_out=1.2) 
        return True

    def wait_after_resonance_kick(self):
        self.sleep(0.3)
        self.wait_down()

    def wait_for_accelerate_ready(self):
        """等待琳奈入场后的目标状态稳定，避免特效遮挡导致一帧误判。"""
        if self.check_res():
            return True
        time_out = self.INTRO_RES_WAIT
        if self.has_intro and self.check_outro() in {'char_aemeath'}:
            time_out = self.AEMEATH_INTRO_RES_WAIT
        # [team] 云端: 动作条变化晚到, 等待时间放宽, 避免明明进了加速状态却判失败直接切人
        if self.task.is_browser():
            time_out = max(time_out, self.CLOUD_INTRO_RES_WAIT)
        return self.task.wait_until(self.check_res, post_action=self.click_with_interval, time_out=time_out)

    def cloud_confirm(self, check):
        # [team] 新增的识别容错: check() 为真直接返回 True; PC 上为假就返回 False (等同内置的单帧判断);
        # [team] 云端为假时再取帧复核 CLOUD_FORTE_CONFIRM 秒 (不点击不跳, 不打断长按), 期间任意一帧为真都算真
        if check():
            return True
        if not self.task.is_browser():
            return False
        return bool(self.task.wait_until(check, time_out=self.CLOUD_FORTE_CONFIRM))

    def get_target_names(self):
        if hasattr(self.task, 'get_target_names'):
            return self.task.get_target_names()
        return 'has_target', 'no_target'

    def find_target_status_in_box(self, box_name):
        try:
            box = self.task.get_box_by_name(box_name)
            return self.task.find_best_match_in_box(box, list(self.get_target_names()),
                                                    threshold=self.RES_CHECK_THRESHOLD)
        except Exception as e:
            self.logger.debug(f'Linnai check res skipped {box_name}: {e}')
            return None

    def check_res(self):
        if not self.task.in_team_and_world():
            return False

        best = self.find_target_status_in_box('target_box_long2')
        if not best:
            best = self.find_target_status_in_box('box_target_enemy_long')
        if not best:
            try:
                best = self.task.find_one('target_box_short', threshold=self.RES_CHECK_THRESHOLD)
            except Exception as e:
                self.logger.debug(f'Linnai check res skipped target_box_short: {e}')
                best = None
        self.logger.debug(f'check res {best}')
        return best

    def is_color_full(self):
        box = self.task.box_of_screen_scaled(5120, 2880, 2846, 2602, 2889, 2690, name='color_full', hcenter=True)
        white_percent = self.task.calculate_color_percentage(forte_white_color, box)
        self.logger.debug(f'forte_color_percent {white_percent}')
        return white_percent > 0.06

    def on_combat_end(self, chars):
        self.switch_other_char()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # Mornye 离场就强制切 Linnai
        if current_char and current_char.char_name == 'char_moning':
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)
