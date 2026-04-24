from dotenv import load_dotenv
load_dotenv()

import io
import pdfplumber
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from app import build_graph

app = FastAPI()
graph = build_graph()


def extract_text_from_pdf(file_bytes: bytes) -> str:
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages).strip()


def run_graph(job_description: str, candidate_resume: str):
    final_state = graph.invoke({
        "job_description": job_description,
        "candidate_resume": candidate_resume,
        "extracted_skills": None,
        "evaluation": None,
        "rejection_email": None,
        "retry_count": 0,
    })
    skills = final_state["extracted_skills"]
    evaluation = final_state["evaluation"]
    rejection = final_state.get("rejection_email")

    return {
        "extracted_skills": {
            "technical_skills": skills.technical_skills,
            "soft_skills": skills.soft_skills,
            "experience_years": skills.experience_years,
        },
        "evaluation": {
            "overall_score": evaluation.overall_score,
            "hire_recommendation": evaluation.hire_recommendation,
            "summary": evaluation.summary,
            "is_confident": evaluation.is_confident,
            "confidence_reason": evaluation.confidence_reason,
            "scores": [
                {"skill": s.skill, "score": s.score, "reasoning": s.reasoning}
                for s in evaluation.scores
            ],
        },
        "rejection_email": {
            "subject": rejection.subject,
            "body": rejection.body,
        } if rejection else None,
        "scoring_attempts": final_state.get("retry_count", 1),
    }


class AnalyzeRequest(BaseModel):
    job_description: str
    candidate_resume: str


@app.post("/api/analyze")
async def analyze(request: AnalyzeRequest):
    return run_graph(request.job_description, request.candidate_resume)


@app.post("/api/analyze-file")
async def analyze_file(
    job_description: str = Form(...),
    resume_file: UploadFile = File(...)
):
    content = await resume_file.read()

    if resume_file.filename.endswith(".pdf"):
        resume_text = extract_text_from_pdf(content)
    elif resume_file.filename.endswith(".txt"):
        resume_text = content.decode("utf-8")
    else:
        raise HTTPException(status_code=400, detail="Only .pdf or .txt files are supported.")

    if not resume_text:
        raise HTTPException(status_code=400, detail="Could not extract text. It may be a scanned PDF.")

    return run_graph(job_description, resume_text)


# Mount static files LAST — after all API routes
app.mount("/", StaticFiles(directory="static", html=True), name="static")
