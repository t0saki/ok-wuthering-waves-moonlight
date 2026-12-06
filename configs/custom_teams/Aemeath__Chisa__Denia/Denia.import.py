import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Denia(BaseChar):
    # [team] 二段大招放完后协奏仍未满时最多再补普攻的时长(秒): 爱弥斯只在变奏入场时爆发, 达妮娅必须满协奏离场
    POST_LIB2_CON_WAIT = 2.5
    # [team] 云端(浏览器)专用: 一段大招放出后这么多秒内, denia_end_lib 模板漏识别时按状态认定下一个大招是二段。
    # [team] 28s 是经验取值(假设二段可用期约 30s), 内置代码里没有这个数字的出处; 若二段一直没放出、R 又在这段时间内转好,
    # [team] 会把新的一段误记成二段, 但只错一次上场(下次上场 lib_1_casted 已是 False, 重新按一段处理), 不会卡住
    CLOUD_LIB1_STATE_TIME = 28

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lib_2 = -1
        self.lib_1_casted = False
        # [team] 一段大招放出的时间, 仅供云端按状态兜底二段识别
        self.lib_1_time = -1

    def reset_state(self):
        super().reset_state()
        self.lib_2 = -1
        self.lib_1_casted = False
        # [team] 同步清掉一段大招时间
        self.lib_1_time = -1

    def lib1_state_pending(self):
        # [team] 仅云端: 模板在压缩画面上可能漏识别, 用"已放一段且黑洞还在"的状态兜底; PC 恒为 False, 与内置一致只信模板
        return (self.task.is_browser() and self.lib_1_casted
                and self.time_elapsed_accounting_for_freeze(self.lib_1_time) < self.CLOUD_LIB1_STATE_TIME)

    def do_perform(self):
        if self.has_intro:
            self.continues_normal_attack(2)
        elif self.lib_1_casted:
            self.continues_normal_attack(1.3)
        duration = 1.2
        if self.lib_1_casted:
            duration = 4.4
        # [team] 本次上场已放出的大招次数: 第二个必然是二段
        libs_this_visit = 0
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < duration:
            self.cycle_start()
            if self.time_elapsed_accounting_for_freeze(self.lib_2) < 10 and self.is_con_full():
                return self.switch_next_char()
            if self.click_resonance()[0]:
                pass
            elif self.liberation_available():
                is_lib2 = self.task.find_one(Labels.denia_end_lib)
                # [team] 入场时已处于"一段已放"状态的话, 这个大招是一段还是二段只能靠模板/云端状态判断
                lib1_pending_on_entry = self.lib_1_casted
                state_lib2 = self.lib1_state_pending()
                if self.click_liberation(wait_if_cd_ready=0):
                    libs_this_visit += 1
                    # [team] 模板识别到二段, 或同一次上场的第二个大招, 或云端按状态认定 → 都按二段收尾
                    if is_lib2 or libs_this_visit >= 2 or state_lib2:
                        self.lib_2 = time.time()
                        self.lib_1_casted = False
                        self.click_echo(time_out=0)
                        # [team] 协奏未满则补普攻到满(有上限)再走: 没有延奏爱弥斯就不会爆发, 整轮要多绕一圈
                        self.continues_normal_attack(self.POST_LIB2_CON_WAIT, until_con_full=True)
                        # [team] 与内置一样不传 free_intro: 游戏里协奏 100% 才有延奏, 只认读满(=1)。读数 0.8~1 时
                        # [team] task.switch_next_char 自己会复读一次, 切人循环里还会再查 is_con_full, 丢帧由它兜住;
                        # [team] 按"接近满"记账会让爱弥斯在没有达妮娅延奏时把 25s CD 的大招交掉
                        return self.switch_next_char()
                    else:
                        self.lib_1_casted = True
                        # [team] 记录一段大招时间
                        self.lib_1_time = time.time()
                        # for i in range(12):
                        #     self.click(after_sleep=0.1)
                        # self.task.send_key('space')
                        # for i in range(12):
                        #     self.click(after_sleep=0.1)
                        # self.click_resonance()
                        # self.click(after_sleep=0.1)
                        self.continues_normal_attack(1.9)
                        # [team] 内置在这里下场, 等下一次上场再普攻 1.3s + 4.4s 循环放二段, 中间夹着爱弥斯空过和千咲短上场,
                        # [team] 云端多两次切人很容易把千咲的 20s 增益拖过期。这里不下场, 把"第二次上场"的流程原样接在后面一口气打完
                        # [team] (E → 黑洞 R → 普攻 → E E → 二段 R → 延奏); 只有确定是全新的一段(入场时不在一段后状态)才这样接,
                        # [team] 判断不清时仍按内置直接下场
                        if lib1_pending_on_entry:
                            return self.switch_next_char()
                        self.continues_normal_attack(1.3)
                        duration = 4.4
                        start = time.time()
                        continue
                pass
            else:
                self.click()
            self.cycle_sleep()

        self.switch_next_char()

    # def click_resonance(self, **kwargs):
    #     if self.task.find_one(Labels.denia_lib2):
    #         return super().click_resonance()
    #     else:
    #         return [False]
    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        if has_intro:
            # [team] 内置用 isinstance(current_char, (Aemeath, Qingxiao)); 队伍自定义的 Aemeath 是从文件独立加载的类,
            # [team] isinstance 是否成立取决于加载器有没有把它伪装成内置类; 改按 char_name 判断, 两种情况下语义都不变
            if (current_char is not None
                    and current_char.char_name in (Labels.char_aemeath, Labels.char_qingxiao)
                    and not self.has_buff()):
                return SwitchPriority.NORMAL
            return SwitchPriority.NO + 1
        elif self.has_buff():
            return SwitchPriority.LOW
        else:
            return super().get_switch_priority(current_char, has_intro, target_low_con)
