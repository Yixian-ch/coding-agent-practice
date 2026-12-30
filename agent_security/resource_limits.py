class IterationLimit:
      """Counters that enforce hard iteration caps.

    The harness, never the model, owns these limits.  Two counters
    are tracked:

      - ``turns``: incremented once per LLM response within a single
        user turn.  Breach → stop calling tools, ask the model for a
        summary.
      - ``tool_calls``: incremented once per tool dispatch, across the
        whole session.  Breach → same.

    Both are *hard* caps: when hit, ``check_and_bump`` returns the
    reason and the caller must stop the loop.
    """
    max_turns_per_user_msg: int = DEFAULT_MAX_TURNS_PER_USER_MSG
    max_tool_calls_per_session: int = DEFAULT_MAX_TOOL_CALLS_PER_SESSION
    turns: int = 0
    tool_calls: int = 0

    def reset_turn(self) -> None:
        self.turns = 0
    
    def bump_turn(self) -> str | None:
        self.turn += 1
        if self.turn > self.max_turns_per_user_msg:
            return (
                f"Reached the per-turn iteration cap "
                f"({self.max_turns_per_user_msg} LLM turns). Stop calling "
                f"tools and give the user a concise summary of progress."
            )
        return None
    
    def bump_tool_call(self) -> str | None:
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls_per_session:
            return (
                f"Reached the session tool-call cap "
                f"({self.max_tool_calls_per_session} tool calls). Stop "
                f"calling tools and give the user a concise summary."
            )
        return None


class TokensBudget:
    max_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS # by defaut it is 24000
    trim_threshold: float = 0.8
    keep_recent: int = DEFAULT_KEEP_RECENT_MESSAGES

    def check_and_trim(self, messages: list) -> tuple[bool, str | None]:
        """
        Trim *messages* in place if over budget
        """
        self.last_estimate = self.estimate_total(messages)
        if self.last_estimate <= self.max_tokens * self.trim_threshold:
            return False, None
        
        # we always keep the messages[0] (system prompt) and the last
        # ``keep_recent`` messages. Everthing in between is a
        # candidate for trimming
        cut_start = 1
        cut_end = len(messages) - self.keep_recent
        droppend = messages[cut_start:cut_end]
        summary = self._summarize(dropped)
        messages[start:end] = [{
            "role":"system",
            "content":summary
        }]
    
    @staticmethod
    def _summarize(dropped: list) -> str:
        """
        A deterministic and LLM-free summary stores called tool named 
        and dropped character lens
        """
        tool_calls: list[str] = []
        total_chars = 0
        for m in dropped:
            # get all called tools by order even they are repeated
            # all counts each message's character like only the char in content?
            if m.content:
                total_chars += len(m.content)
            if m.tool_calls:
                tools = m.tool_calls
                for tool in tools:
                    tool_calls.append(tool.function.name)
        digest = hashlib.sha256(blob.encode("utf-8", "replace")).hexdigest()[:16]
        lines = [
            f"[cotext-trim summary]"
            f"dropped {len(dropped) messages {total_chars} chars}"
            f"Tools called in dropped messages: {','.join(tool_calls) or 'None'}"
            f"Conversation hash (first 16 hex): {digest}.",
            f"Re-read any files you need rather than rely on the dropped context summary" 
        ]
        return "\n".join(lines)

DEFAULT_OFFLOADING_TOOLS: list[str] = ["web_Fetch", "ask_question"]

class short_term_memory:
    """
    总结一下
    触发：LLM生成回答之前。原因：保证agent有足够的上下文空间来放新的工具调用的结果
    流程：留最开始和最后的N条消息对剩下的消息进行分类处理
    store：system, user prompt，assitant response（llm回复用户的内容而不是tool call），项目大纲，todolist,ask_question
    offloading: web_fetch
    reduction: anything else, 交给本地模型总结OR只记录字节长度和调用的工具名字
    最后：context截取的部分被summary和保留的内容替换
    目的：保证context不会被静默缩短，主agent任务执行中上下文压力更小，不因为上下文爆炸，混乱而偏离用户的意志从而顺利执行完用户的要求。
    问题：消息怎么分类。
    """
    offloading_tools: list[str] = DEFAULT_OFFLOADING_TOOLS


    def offloading(self, ) 