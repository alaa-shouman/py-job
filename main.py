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
    keywords: str = "Software Engineer,React,React Native", 
    location: str = "Remote", 
    results: int = 50, 
    hours_old: int = 48,
    prioritize_lebanon: bool = True
):
    """
    Scrape job listings with optional Lebanon and Gulf countries prioritization.
    
    Args:
        keywords: Comma-separated job keywords (e.g., "Software Engineer,React")
        location: Job location (ignored if prioritize_lebanon=True)
        results: Number of results per keyword per location
        hours_old: Filter jobs posted within this many hours
        prioritize_lebanon: If True, searches Lebanon first, then Saudi & UAE (default: True)
    
    Returns:
        JSON with job listings sorted by location priority
    """
    keywords_list = [k.strip() for k in keywords.split(",")]
    result = scrape_jobs_by_keyword(
        keywords=keywords_list,
        location=location,
        results_wanted=results,
        hours_old=hours_old,
        prioritize_lebanon=prioritize_lebanon
    )
    
    return result


@app.get("/health")
def health_check():
    """Health check endpoint for monitoring."""
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
    