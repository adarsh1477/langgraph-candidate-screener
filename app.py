from dotenv import load_dotenv
load_dotenv()

from typing import List, Optional
from pydantic import BaseModel, Field
from langchain_anthropic import ChatAnthropic
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, END
from typing_extensions import TypedDict


# ── Pydantic output schemas ──────────────────────────────────────────────────

class ExtractedSkills(BaseModel):
    technical_skills: List[str] = Field(description="Hard/technical skills required")
    soft_skills: List[str] = Field(description="Soft/interpersonal skills required")
    experience_years: int = Field(description="Minimum years of experience required")


class SkillScore(BaseModel):
    skill: str
    score: int = Field(description="Score 0-10 for how well candidate matches this skill")
    reasoning: str


class CandidateEvaluation(BaseModel):
    scores: List[SkillScore]
    overall_score: float = Field(description="Weighted overall score 0-100")
    hire_recommendation: str = Field(description="Strong Yes / Yes / Maybe / No")
    summary: str
    is_confident: bool = Field(description="True if you have enough resume info to score accurately. False if resume is too vague or missing key details.")
    confidence_reason: str = Field(description="If not confident, explain exactly what info is missing. If confident, say 'sufficient information'.")


class RejectionEmail(BaseModel):
    subject: str
    body: str


# ── Graph State ───────────────────────────────────────────────────────────────

class GraphState(TypedDict):
    job_description: str
    candidate_resume: str
    extracted_skills: Optional[ExtractedSkills]
    evaluation: Optional[CandidateEvaluation]
    rejection_email: Optional[RejectionEmail]
    retry_count: int                              # tracks how many times we've re-scored


# ── LLM ──────────────────────────────────────────────────────────────────────

llm = ChatAnthropic(model="claude-sonnet-4-6", temperature=0)


# ── Node 1: Extract Skills ────────────────────────────────────────────────────

def extract_skills_node(state: GraphState) -> dict:
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a technical recruiter. Extract required skills from job descriptions precisely."),
        ("human", "Extract all skills from this job description:\n\n{job_description}")
    ])
    chain = prompt | llm.with_structured_output(ExtractedSkills)
    result = chain.invoke({"job_description": state["job_description"]})
    return {"extracted_skills": result}


# ── Node 2: Score Candidate ───────────────────────────────────────────────────

def score_candidate_node(state: GraphState) -> dict:
    skills = state["extracted_skills"]
    all_skills = skills.technical_skills + skills.soft_skills
    retry_count = state.get("retry_count", 0)

    # On retries, push Claude to be more decisive and explicit
    strictness = ""
    if retry_count > 0:
        strictness = (
            f"\n\nIMPORTANT: This is retry attempt {retry_count}. "
            "You previously said you were not confident. "
            "Look harder at the resume for implicit evidence. "
            "If a skill is not mentioned at all, score it 0. "
            "You must return is_confident=true this time unless the resume is completely empty."
        )

    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a senior technical recruiter. Score candidates honestly and precisely."),
        ("human", (
            "Score this candidate's resume against each required skill.\n\n"
            "Required skills: {skills}\n"
            "Required experience: {experience_years} years\n\n"
            "Candidate resume:\n{resume}\n\n"
            "Score each skill 0-10, give an overall score 0-100, hire recommendation, "
            "and state whether you are confident in your scoring.{strictness}"
        ))
    ])
    chain = prompt | llm.with_structured_output(CandidateEvaluation)
    result = chain.invoke({
        "skills": ", ".join(all_skills),
        "experience_years": skills.experience_years,
        "resume": state["candidate_resume"],
        "strictness": strictness,
    })
    return {
        "evaluation": result,
        "retry_count": retry_count + 1,
    }


# ── Node 3: Write Rejection Email ─────────────────────────────────────────────

def rejection_email_node(state: GraphState) -> dict:
    evaluation = state["evaluation"]
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a kind but honest HR professional. Write professional rejection emails."),
        ("human", (
            "Write a rejection email for a candidate who scored {score}/100.\n\n"
            "Their summary: {summary}\n\n"
            "Be respectful, brief, and mention 1-2 specific gaps without being harsh."
        ))
    ])
    chain = prompt | llm.with_structured_output(RejectionEmail)
    result = chain.invoke({
        "score": evaluation.overall_score,
        "summary": evaluation.summary,
    })
    return {"rejection_email": result}


# ── Router: runs after Node 2 ─────────────────────────────────────────────────

def route_after_scoring(state: GraphState) -> str:
    evaluation = state["evaluation"]
    retry_count = state.get("retry_count", 0)

    # Loop back if not confident and haven't hit the retry limit
    if not evaluation.is_confident and retry_count < 3:
        print(f"  [Router] Not confident (attempt {retry_count}/3) — retrying. Reason: {evaluation.confidence_reason}")
        return "score_candidate"

    # Confident (or max retries hit) — now decide pass/fail
    if evaluation.overall_score < 40:
        return "write_rejection"

    return END


# ── Build Graph ───────────────────────────────────────────────────────────────

def build_graph():
    graph = StateGraph(GraphState)

    graph.add_node("extract_skills", extract_skills_node)
    graph.add_node("score_candidate", score_candidate_node)
    graph.add_node("write_rejection", rejection_email_node)

    graph.set_entry_point("extract_skills")
    graph.add_edge("extract_skills", "score_candidate")

    graph.add_conditional_edges(
        "score_candidate",
        route_after_scoring,
        {
            "score_candidate": "score_candidate",   # loop back
            "write_rejection": "write_rejection",
            END: END,
        }
    )

    graph.add_edge("write_rejection", END)

    return graph.compile()
