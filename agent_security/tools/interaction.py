def ask_question(question: str) -> str:
    """
    This function allows agent to generate a question and receive users answer
    this is an interactive function
    """
    print(f"\n [agent]: {question}")
    try:
        answer = input(" Your anwer: ").strip()
    except EOFError:
        return ("no answer - EOF")
    return answer if answer else "(no answer provided)"