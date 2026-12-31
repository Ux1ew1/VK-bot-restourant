from .models import Question


def missing_questions(questions: list[Question], answers: dict[str, str]) -> list[str]:
    return [q.code for q in sorted(questions, key=lambda q: (q.position, q.code))
            if q.required and not answers.get(q.code, "").strip()]
