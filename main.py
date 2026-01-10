from fastapi import FastAPI
from scraper import scrape_jobs_by_keyword
import uvicorn

app = FastAPI(
    title="Job Scraper API",
    description="API for scraping job listings from LinkedIn and Indeed",
    version="1.0.0"
)


@app.get("/scrape")
def fetch_jobs(
    titles: str = "Software Engineer", 
    skills: str = "React", 
    results: int = 50, 
    hours_old: int = 48,
    lebanon: bool = False,
):
    """
    Scrape job listings using personalized priority strategy for Lebanese developers.
    
    Strategies:
    1. Lebanon / Remote
    2. Lebanon / Hybrid
    3. Gulf (Saudi, UAE) / Remote
    4. Gulf / Hybrid
    
    Args:
        titles: Comma-separated job titles (e.g., "Software Engineer,Frontend Developer")
        skills: Comma-separated skills (e.g., "React,Python")
        results: Number of results per keyword per strategy
        hours_old: Filter jobs posted within this many hours
    
    Returns:
        JSON with job listings sorted by location priority, filtered by title and date.
    """
    titles_list = [t.strip() for t in titles.split(",")]
    skills_list = [s.strip() for s in skills.split(",")] if skills else []
    
    result = scrape_jobs_by_keyword(
        titles=titles_list,
        skills=skills_list,
        results_wanted=results,
        hours_old=hours_old,
        lebanon=lebanon
    )
    
    return result


@app.get("/health")
def health_check():
    """Health check endpoint for monitoring."""
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
    