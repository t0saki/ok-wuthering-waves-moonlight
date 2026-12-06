import time

# [team] 用 char_name 识别队友: 自定义类由 importlib 单独加载, 不能用 isinstance 判断内置类
from src.Labels import Labels
# [team] 追加导入 SwitchPriority, 用于固定本队切人顺序
from src.char.BaseChar import BaseChar, CharType, SwitchPriority, get_default_buff_time


class Chisa(BaseChar):
    SUPPORT_ACTION_DURATION = 1.2
    SUPPORT_LONG_ACTION_DURATION = 10.0
    INTRO_NORMAL_ATTACK_DURATION = 2.0
    # [team] 电锯打完后协奏达到此比例才补普攻; 差得远就不补, 直接切人, 协奏留到下次上场继续攒
    TEAM_CON_TOP_UP_MIN = 0.8
    # [team] 补普攻的时间上限(秒), 到点不管协奏满没满都切人
    TEAM_CON_TOP_UP_DURATION = 2.0
    # [team] 云端按住E进电锯后等回路图标刷新的最长时间(秒); 视频流有延迟, 松键后第一帧可能还是旧画面
    CLOUD_FORTE_CONFIRM_TIME = 0.5
    # [team] 单次上场按住E进电锯最多允许失败的次数; 回路误判为满时原版会反复空按E(每次1.2s)直到10s超时
    TEAM_FORTE_MAX_FAILS = 2
    # [team] 千咲准备下场时, 穗穗的16s锁剩余不超过这么多秒就普攻等她解锁(保住 千咲→穗穗 的顺序); 剩余更多就不等, 直接交给玄翎
    TEAM_SUISUI_LOCK_WAIT_MAX = 2.0

    def is_dps_config(self):
        return self.task and self.task.char_config.get("Chisa DPS")

    def get_char_type(self):
        if self.is_dps_config():
            return CharType.MAIN_DPS
        return super().get_char_type()

    def get_buff_time(self):
        if self.is_dps_config():
            return get_default_buff_time(CharType.MAIN_DPS)
        return super().get_buff_time()

    def do_perform(self):
        if self.is_dps_config():
            return self.do_dps_perform()
        return self.do_support_perform()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 固定轴 千咲→穗穗→玄翎: 玄翎下场必接千咲(千咲处于16s治疗锁时选人器自动改选穗穗或走兜底)
        current_name = getattr(current_char, 'char_name', None)
        if current_name == Labels.yangyang_sp:
            return SwitchPriority.MUST
        # [team] 穗穗延奏的增伤和烟岚只给下一个登场角色, 必须直接交给玄翎, 所以穗穗下场不接千咲; 队里没有玄翎时不拦, 避免无人可切
        if current_name == Labels.char_suisui and self.team_has_char(Labels.yangyang_sp):
            return SwitchPriority.NO
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def team_has_char(self, char_name):
        # [team] 按 char_name 查找队友是否在队
        return any(char is not None and char.char_name == char_name
                   for char in getattr(self.task, 'chars', []))

    def get_team_char(self, char_name):
        # [team] 按 char_name 取队友对象, 不在队返回 None
        for char in getattr(self.task, 'chars', []):
            if char is not None and char.char_name == char_name:
                return char
        return None

    def suisui_not_ready(self, suisui):
        # [team] 穗穗此刻是否会被选人器排除: 通用16s治疗锁未过, 或她自己的切人优先级返回NO
        return (suisui.healer_full_con_switch_locked()
                or suisui.get_switch_priority(current_char=self, has_intro=True) <= SwitchPriority.NO)

    def wait_suisui_lock(self):
        # [team] 穗穗满协奏下场到千咲打完长轴大约15~19.5s, 正好压在穗穗16s锁的边界上: 差一点没解锁时原本会改交玄翎,
        # [team] 顺序漂成 千咲→玄翎→穗穗→玄翎→千咲。锁只剩不到 TEAM_SUISUI_LOCK_WAIT_MAX 秒时普攻等到解锁再切人(有上限);
        # [team] 剩余更多(千咲走短轴提前下场等情况)不等, 仍按原逻辑交给玄翎, 之后自行回到固定顺序
        suisui = self.get_team_char(Labels.char_suisui)
        if suisui is None or suisui.last_full_con_switch_time < 0 or not self.suisui_not_ready(suisui):
            return
        remaining = suisui.HEALER_FULL_CON_SWITCH_LOCKOUT - self.time_elapsed_accounting_for_freeze(
            suisui.last_full_con_switch_time)
        if remaining > self.TEAM_SUISUI_LOCK_WAIT_MAX or remaining < -0.5:
            return
        self.logger.info(f'Chisa wait {remaining:.2f}s for Suisui switch lockout')
        # [team] 等待上限 = 剩余锁时间 + 0.3s 余量, 超时照常切人(届时选人器会改选玄翎)
        self.continues_click_until(lambda: not self.suisui_not_ready(suisui), time_out=max(remaining, 0) + 0.3)

    def do_support_perform(self):
        # [team] 原版要求"有变奏且20s buff已过期"才打长轴; 本队千咲回场间隔在16~27s, 卡在20s边界会随机变短轴,
        # [team] 协奏不满就切走, 穗穗拿不到变奏。改为: 有变奏且不在16s治疗锁内就打长轴(锁内上场只会是选人器兜底, 技能都在冷却, 走短轴);
        # [team] 长轴循环里协奏一满立刻切人, 时间上限仍是原版10s
        needs_long_actions = self.has_intro and not self.healer_full_con_switch_locked()
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_NORMAL_ATTACK_DURATION)

        duration = (self.SUPPORT_LONG_ACTION_DURATION
                    if needs_long_actions else self.SUPPORT_ACTION_DURATION)
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo(time_out=0)

        # [team] 本次上场进电锯失败的次数
        forte_fails = 0
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < duration:
            self.cycle_start()
            if self.is_con_full():
                # [team] 切人前若穗穗的锁只差一点, 先普攻等她解锁
                self.wait_suisui_lock()
                return self.switch_next_char()
            if self.liberation_available():
                self.click_liberation(wait_if_cd_ready=0)
            # [team] 进电锯失败满 TEAM_FORTE_MAX_FAILS 次后本次上场不再尝试, 改走下面的E/普攻攒协奏
            elif forte_fails < self.TEAM_FORTE_MAX_FAILS and self.is_forte_full():
                if self.perform_forte():
                    # [team] 电锯打完协奏只差一点时补普攻到满(有上限), 让穗穗拿到变奏走重击启动
                    self.top_up_concerto()
                    break
                # [team] 记一次失败
                forte_fails += 1
            elif self.click_resonance(time_out=0)[0]:
                pass
            else:
                self.click()
            self.cycle_sleep()

        # [team] 同上: 切人前若穗穗的锁只差一点, 先普攻等她解锁
        self.wait_suisui_lock()
        return self.switch_next_char()

    def do_dps_perform(self):
        timeout = 2.5
        self.check_f_on_switch = True
        if self.has_intro:
            self.continues_normal_attack(0.8)
            timeout = 2.3
        if self.flying() and not self.liberation_available() and not self.resonance_available():
            self.wait_down()
        self.click_echo()
        start = time.time()
        under_liber = False
        while time.time() - start < timeout:
            if time.time() - start < 0.5 and self.click_liberation():
                start = time.time()
                under_liber = True
                timeout = 10
                self.sleep(0.2)
            if time.time() - start < 0.5 and not self.is_forte_full() and self.click_resonance()[0]:
                start = time.time()
                if timeout != 10:
                    timeout = 1.7
            if (under_liber or self.is_dps_config()) and self.is_forte_full() and self.perform_forte():
                self.check_f_on_switch = False
                return self.switch_next_char()
            self.click()
            self.check_combat()
            self.task.next_frame()
        self.switch_next_char()

    def perform_forte(self):
        if self.flying():
            self.wait_down()
        self.task.send_key(self.get_resonance_key(), down_time=1.2)
        # [team] 云端: 松开E后的第一帧可能还是旧画面, 单帧误判"回路仍满"会跳过整段电锯; 改为限时等图标刷新, PC保持原版单帧判断
        if self.task.is_browser():
            if not self.cloud_forte_consumed():
                return False
        elif self.is_forte_full():
            return False
        self.heavy_attack(3.5)
        return True

    def cloud_forte_consumed(self):
        # [team] 云端: CLOUD_FORTE_CONFIRM_TIME 内要连续两帧都读到"回路不再满"才认定进了电锯,
        # [team] 单独一帧噪声/丢帧不会触发3.5s重击; 第一帧赶在时限内读到时, 第二帧确认不受时限截断
        start = time.time()
        while time.time() - start < self.CLOUD_FORTE_CONFIRM_TIME:
            if not self.is_forte_full():
                self.task.next_frame()
                if not self.is_forte_full():
                    return True
            self.task.next_frame()
        return False

    def top_up_concerto(self):
        # [team] 只在协奏已接近满时补普攻, 最多 TEAM_CON_TOP_UP_DURATION 秒, 协奏满立即返回
        if self.is_con_full():
            return
        if self.get_current_con() < self.TEAM_CON_TOP_UP_MIN:
            return
        self.continues_normal_attack(self.TEAM_CON_TOP_UP_DURATION, until_con_full=True)
