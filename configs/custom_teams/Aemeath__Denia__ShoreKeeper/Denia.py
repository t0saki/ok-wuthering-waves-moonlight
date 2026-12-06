import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Denia(BaseChar):
    # [team] 估计值(未实测): 一段解放的黑洞/二段可用期按约 30 秒算, 超过后"一段已放"状态作废
    TEAM_BLACK_HOLE_DURATION = 30
    # [team] 为补满协奏多留场的上限(秒): 协奏满才有延奏 14 秒增益和爱弥斯的变奏入场; 云端读帧/按键有延迟多给 1 秒
    TEAM_FILL_CON_AFTER_LIB2 = 2.0
    TEAM_FILL_CON_NO_LIB2 = 4.0
    TEAM_FILL_CON_CLOUD_EXTRA = 1.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lib_2 = -1
        self.lib_1_casted = False
        # [team] 一段解放的释放时间, 用来让 lib_1_casted 过期
        self.lib_1_time = -1

    def reset_state(self):
        super().reset_state()
        self.lib_2 = -1
        self.lib_1_casted = False
        # [team] 同步重置
        self.lib_1_time = -1

    def team_fill_con(self, time_out):
        # [team] 二段解放后有上限地普攻(E 好了就放)直到协奏满; 是否带变奏仍由 switch_next_char 自己复核, 这里只决定多打几下
        if self.task.is_browser():
            time_out += self.TEAM_FILL_CON_CLOUD_EXTRA
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < time_out:
            if self.is_con_full():
                return True
            if not self.click_resonance()[0]:
                self.click()
            self.sleep(0.1)
        return False

    def do_perform(self):
        # [team] 上次只放了一段且黑洞已过期(>30秒)时清掉状态, 否则本轮会按"等二段"的时长空转
        if self.lib_1_casted and self.time_elapsed_accounting_for_freeze(
                self.lib_1_time) > self.TEAM_BLACK_HOLE_DURATION:
            self.lib_1_casted = False
        if self.has_intro:
            self.continues_normal_attack(2)
        elif self.lib_1_casted:
            self.continues_normal_attack(1.3)
        duration = 1.2
        if self.lib_1_casted:
            duration = 4.4
        # [team] 原版时长(duration)打完后, 协奏没满最多再留 fill_budget 秒; 多留期间仍走同一套分支(E/解放亮了照放)
        fill_budget = self.TEAM_FILL_CON_NO_LIB2
        if self.task.is_browser():
            fill_budget += self.TEAM_FILL_CON_CLOUD_EXTRA
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < duration + fill_budget:
            self.cycle_start()
            # [team] 原版时长已到, 只是为补协奏多留: 协奏满了就走
            # [team] 例外: 一段已放且解放又亮着(二段待放)时不走, 让下面的分支先把二段放掉; 总时长仍受循环条件限制
            if self.time_elapsed_accounting_for_freeze(start) >= duration and self.is_con_full() and not (
                    self.lib_1_casted and self.liberation_available()):
                break
            if self.time_elapsed_accounting_for_freeze(self.lib_2) < 10 and self.is_con_full():
                return self.switch_next_char()
            if self.click_resonance()[0]:
                pass
            elif self.liberation_available():
                # [team] 二段判定 = 模板命中 或 一段已放且未过期(lib_1_casted, 本轮或上一轮放的都算, 开头有 30 秒过期):
                # [team] 一段之后解放再次亮起按二段认定, 模板漏检(云端分数偏低)时不会把真二段记成一段、状态机错位
                is_lib2 = self.task.find_one(Labels.denia_end_lib) or self.lib_1_casted
                if self.click_liberation(wait_if_cd_ready=0):
                    if is_lib2:
                        self.lib_2 = time.time()
                        self.lib_1_casted = False
                        self.click_echo(time_out=0)
                        # [team] 二段后协奏通常已满; 没满就在上限内补几下再走, 保证爱弥斯带变奏入场
                        self.team_fill_con(self.TEAM_FILL_CON_AFTER_LIB2)
                        return self.switch_next_char()
                    else:
                        self.lib_1_casted = True
                        # [team] 记录一段时间
                        self.lib_1_time = time.time()
                        # for i in range(12):
                        #     self.click(after_sleep=0.1)
                        # self.task.send_key('space')
                        # for i in range(12):
                        #     self.click(after_sleep=0.1)
                        # self.click_resonance()
                        # self.click(after_sleep=0.1)
                        self.continues_normal_attack(1.9)
                        # [team] 原版放完一段就切走, 靠爱弥斯空切回来再放二段; 固定轴里一次站场打完:
                        # [team] 接上原版回场时的 1.3 秒普攻, 再给 4.4 秒窗口打 E 和二段(与原版二段阶段同参数)
                        self.continues_normal_attack(1.3)
                        duration = 4.4
                        start = time.time()
                        continue
                pass
            else:
                self.click()
            self.cycle_sleep()

        # [team] 本轮没放出二段就离场时声骸别漏放(原版只在二段后放声骸); time_out=0 会绕过 click_echo 里
        # [team] "大世界不用火系摩托声骸"的保护, 所以这一处新增的调用在大世界自动战斗时跳过
        if not self.is_open_world_auto_combat():
            self.click_echo(time_out=0)
        self.switch_next_char()

    # def click_resonance(self, **kwargs):
    #     if self.task.find_one(Labels.denia_lib2):
    #         return super().click_resonance()
    #     else:
    #         return [False]
    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # [team] 队友也是自定义类(不是内置类的子类)时原版的 isinstance(current_char, Aemeath) 会失效, 改按 char_name 判断
        current_name = current_char.char_name if current_char else None
        # [team] 固定轴: 守岸人离场必接达妮娅(原版带变奏时是 NO+1, 会把守岸人的延奏让给爱弥斯空切一次)
        if current_name == Labels.char_shorekeeper:
            return SwitchPriority.MUST if has_intro else SwitchPriority.HIGH
        # [team] 爱弥斯离场固定回守岸人(本队守岸人已关闭治疗锁定, 恒为 NORMAL); 达妮娅只保留最低的非 NO 优先级作兜底, 不会全员 NO
        if current_name == Labels.char_aemeath:
            return SwitchPriority.NO + 1 if has_intro else SwitchPriority.LOW
        if has_intro:
            from src.char.Aemeath import Aemeath
            from src.char.Qingxiao import Qingxiao

            if isinstance(current_char, (Aemeath, Qingxiao)) and not self.has_buff():
                return SwitchPriority.NORMAL
            return SwitchPriority.NO + 1
        elif self.has_buff():
            return SwitchPriority.LOW
        else:
            return super().get_switch_priority(current_char, has_intro, target_low_con)
