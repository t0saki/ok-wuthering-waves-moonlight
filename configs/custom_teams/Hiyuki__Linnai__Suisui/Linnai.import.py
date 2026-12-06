# [team] 仅用于记录蓄力重击按住时长的日志
import time

from src.char.BaseChar import BaseChar, SwitchPriority, forte_white_color

class Linnai(BaseChar):
    RES_CHECK_THRESHOLD = 0.6
    INTRO_RES_WAIT = 1.0
    AEMEATH_INTRO_RES_WAIT = 1.6
    # [team] 仅云端(is_browser)使用: 输入→画面多 50~150ms 且偶有丢帧, 给 ≤1.2 秒的短判定窗口各加这么多 (秒)
    CLOUD_EXTRA_WAIT = 0.3
    # [team] 仅云端使用: 蓄力重击时"回路图标消失"需要持续这么久才松手 (秒), 过滤压缩画面的单帧漏检
    CLOUD_SETTLE = 0.15
    # [team] 切人前协奏已到这个比例但没满时, 补普攻到满
    CON_TOP_UP_MIN = 0.75
    # [team] 补协奏的最长时间 (秒), 保证琳奈在场时间有上限
    CON_TOP_UP_TIME_OUT = 2.0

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
        # [team] 本队核心是把琳奈延奏(只给入场者、时间最短)交给绯雪: 协奏只差一点时补几下普攻凑满再切
        self.top_up_concerto()
        return self.switch_next_char()

    def top_up_concerto(self):
        # [team] 新增: 协奏 ≥ CON_TOP_UP_MIN 且未满时普攻到满, 最多 CON_TOP_UP_TIME_OUT 秒; 协奏太低则不拖时间直接切
        if self.is_con_full():
            return
        if self.get_current_con() < self.CON_TOP_UP_MIN:
            return
        self.continues_click_until(self.is_con_full, self.CON_TOP_UP_TIME_OUT)

    def cloud_extra(self):
        # [team] 新增: 云端返回 CLOUD_EXTRA_WAIT, PC 返回 0 (PC 的等待窗口与内置完全一致)
        return self.CLOUD_EXTRA_WAIT if self.task.is_browser() else 0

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
        self.task.wait_until(self.is_mouse_forte_full, post_action=self.click, time_out=2)
        self.task.mouse_down()
        # [team] 记录按住起点, 下面打日志用
        hold_start = time.time()
        # [team] 云端: "回路图标消失"要持续 CLOUD_SETTLE 秒才松手, 防单帧漏检把蓄力重击打断(断了就进不了加速状态); PC 传 -1 即内置默认
        if self.task.wait_until(lambda: not self.is_mouse_forte_full(), time_out=5,
                                settle_time=self.CLOUD_SETTLE if self.task.is_browser() else -1):
            self.task.mouse_up()
            # [team] 云端首跑核对用: 若按住明显变长且 "fails entering accelerate mode" 比 PC 多, 就去掉琳奈的 CLOUD_SETTLE
            self.logger.info(f'Linnai charge_heavy released after {time.time() - hold_start:.2f}s')
            self.sleep(0.4)
            self.perform_under_intro()
        else:
            self.task.mouse_up()
            # [team] 同上: 5 秒内回路图标一直没消失(蓄力重击没打出来)
            self.logger.info(f'Linnai charge_heavy not released in {time.time() - hold_start:.2f}s')
            
    def perform_under_intro(self):
        if not self.wait_for_accelerate_ready():
            self.logger.debug(f'Linnai fails entering accelerate mode!')
            return False
        # [team] 云端短窗口 +0.3 秒 (cloud_extra 在 PC 为 0)
        self.task.wait_until(lambda: self.is_color_full() or self.is_con_full(), post_action=self.click,
                                     time_out=1 + self.cloud_extra())
        if self.task.wait_until(lambda: not self.is_forte_full(),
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
            # [team] 云端短窗口 +0.3 秒 (cloud_extra 在 PC 为 0)
            self.task.wait_until(self.is_con_full, post_action=self.click_with_interval, time_out=1.2 + self.cloud_extra())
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
        # [team] 云端: 进入加速状态后 HUD 变化晚一点才传到画面, 等待窗口 +0.3 秒 (cloud_extra 在 PC 为 0)
        time_out += self.cloud_extra()
        return self.task.wait_until(self.check_res, post_action=self.click_with_interval, time_out=time_out)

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
        # [team] 固定轮转 穗穗→琳奈→绯雪: 穗穗下场(不论协奏是否读满)必定先上琳奈, 不让通用选择器把穗穗延奏直接给绯雪而跳过琳奈
        if current_char and current_char.char_name == 'char_suisui':
            return SwitchPriority.MUST
        return super().get_switch_priority(current_char, has_intro, target_low_con)
