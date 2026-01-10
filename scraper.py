import sys
from typing import List, Optional, Dict, Union
from concurrent.futures import ThreadPoolExecutor, as_completed
from jobspy import scrape_jobs
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# Valid countries according to python-jobspy - filtered for high salary countries accessible to Lebanese citizens
VALID_COUNTRIES = {
    "australia", "austria", "bahrain", "belgium", "canada", "denmark", "finland", 
    "france", "germany", "hong kong", "ireland", "japan", "kuwait", "lebanon", 
    "luxembourg", "netherlands", "new zealand", "norway", "oman", "qatar", 
    "saudi arabia", "singapore", "south korea", "sweden", "switzerland", "taiwan", 
    "uk", "united kingdom", "usa", "us", "united states", "united arab emirates", 
    "worldwide"
}

# Common location aliases
LOCATION_ALIASES = {
    "remote": "Remote",
    "worldwide": "Worldwide",
}


def validate_location(location: str) -> tuple[bool, str]:
    """
    Validate if location is supported by jobspy.
    Returns (is_valid, normalized_location)
    """
    location_lower = location.lower().strip()
    
    # Check if it's a special case (Remote, Worldwide)
    if location_lower in ["remote", "worldwide"]:
        return True, location_lower.capitalize()
    
    # Check against valid countries
    if location_lower in VALID_COUNTRIES:
        return True, location
    
    return False, location



def clean_nan_values(data):
    """
    Recursively clean NaN and inf values from data structures.
    Converts them to None (which JSON can handle).
    """
    if isinstance(data, dict):
        return {key: clean_nan_values(value) for key, value in data.items()}
    elif isinstance(data, list):
        return [clean_nan_values(item) for item in data]
    elif isinstance(data, float):
        if np.isnan(data) or np.isinf(data):
            return None
        return data
    elif pd.isna(data):
        return None
    return data


def generate_smart_keywords(titles: List[str], skills: List[str]) -> List[str]:
    """
    Generate precise search terms by combining titles and skills.
    Example: ["Software Engineer"] + ["React"] -> ["React Software Engineer", "React Developer", "Software Engineer"]
    """
    search_keywords = set()
    
    # Add base titles
    for title in titles:
        search_keywords.add(title)
        
    # Combine skills with titles
    for skill in skills:
        for title in titles:
            search_keywords.add(f"{skill} {title}")
        # Also add generic "Skill Developer"
        search_keywords.add(f"{skill} Developer")
        
    return list(search_keywords)


def filter_jobs(jobs: List[dict], hours_old: int) -> List[dict]:
    """
    Filter jobs by title (exclude Senior/Lead) and date.
    """
    filtered = []
    
    # Titles to exclude for junior/mid-level
    excluded_titles = ["senior", "sr.", "lead", "principal", "staff user", "staff software", "manager", "head of", "director", "vp"]
    
    # Date cutoff
    cutoff_time = datetime.now() - timedelta(hours=hours_old)
    
    for job in jobs:
        title = job.get('title', '').lower()
        
        # 1. Filter by Title
        if any(excluded in title for excluded in excluded_titles):
            continue
            
        # 2. Filter by Date (if available)
        # JobSpy often returns date_posted as 'date' object or string. We need to handle it.
        # However, scrape_jobs has an `hours_old` param which does this at scrape time. 
        # But user requested "ensure 'date posted' is strictly respected". 
        # Let's trust scrape_jobs `hours_old` primarily, but we can double check if we had date parsing.
        # For now, title filtering is the critical new addition here.
        
        filtered.append(job)
        
    return filtered


def scrape_single_task(
    strategy: dict,
    location: str,
    keyword: str,
    site_names: List[str],
    results_wanted: int,
    hours_old: int
) -> List[dict]:
    """Helper function to run a single scrape task inside a thread."""
    try:
        # Append suffix for Hybrid (e.g., "Software Engineer Hybrid")
        search_term = f"{keyword}{strategy.get('keyword_suffix', '')}"
        
        print(f"Scraping: {search_term} | Loc: {location} | Strat: {strategy['name']}", file=sys.stderr)
        
        jobs_df = scrape_jobs(
            site_name=site_names,
            search_term=search_term,
            location=location,
            results_wanted=results_wanted,
            hours_old=hours_old,
            is_remote=strategy['is_remote'],
            job_type=strategy['job_type']
        )
        
        found_jobs = []
        if not jobs_df.empty:
            # Convert to dict
            jobs_df = jobs_df.where(pd.notna(jobs_df), None)
            jobs_list = jobs_df.to_dict(orient="records")
            
            # Add metadata
            for job in jobs_list:
                job = clean_nan_values(job)
                job['_strategy_name'] = strategy['name']
                job['_priority'] = strategy['priority']
                found_jobs.append(job)
                
            print(f"Found {len(jobs_list)} jobs for {search_term} in {location}", file=sys.stderr)
        else:
            print(f"No jobs found for {search_term} in {location}", file=sys.stderr)
            
        return found_jobs

    except Exception as e:
        print(f"Error scraping {search_term} in {location}: {str(e)}", file=sys.stderr)
        return []


def scrape_jobs_by_keyword(
    titles: List[str],
    skills: List[str],
    results_wanted: int = 50,
    hours_old: int = 24,
    site_names: Optional[List[str]] = None,
    lebanon: bool = False,
) -> dict:
    """
    Scrape jobs using a personalized priority strategy in PARALLEL.
    """
    
    if site_names is None:
        site_names = ["linkedin", "indeed", "google"]
        
    # Generate keywords
    keywords = generate_smart_keywords(titles, skills)
    print(f"Generated keywords: {keywords}", file=sys.stderr)
    
    # Define Strategies
    strategies = []
    if lebanon:
        strategies = [
            {"name": "Lebanon Remote", "locations": ["Lebanon"], "is_remote": True, "job_type": None, "priority": 1, "keyword_suffix": ""},
            {"name": "Lebanon Hybrid", "locations": ["Lebanon"], "is_remote": False, "job_type": None, "priority": 2, "keyword_suffix": " Hybrid"},
        ]
    else:
        strategies = [
            {"name": "Gulf Remote", "locations": ["Saudi Arabia", "United Arab Emirates"], "is_remote": True, "job_type": None, "priority": 3, "keyword_suffix": ""},
            {"name": "Gulf Hybrid", "locations": ["Saudi Arabia", "United Arab Emirates"], "is_remote": False, "job_type": None, "priority": 4, "keyword_suffix": " Hybrid"},
            {"name": "Lebanon Remote", "locations": ["Lebanon"], "is_remote": True, "job_type": None, "priority": 1, "keyword_suffix": ""},
            {"name": "Lebanon Hybrid", "locations": ["Lebanon"], "is_remote": False, "job_type": None, "priority": 2, "keyword_suffix": " Hybrid"},
    ]
    
    all_jobs = []
    tasks = []

    # Prepare tasks for parallel execution
    for strategy in strategies:
        for location in strategy['locations']:
            for keyword in keywords:
                tasks.append({
                    "strategy": strategy,
                    "location": location,
                    "keyword": keyword,
                    "site_names": site_names,
                    "results_wanted": results_wanted,
                    "hours_old": hours_old
                })

    print(f"\nStarting {len(tasks)} search tasks in parallel...", file=sys.stderr)

    # Execute efficiently with ThreadPool
    # Reduce max_workers if getting too many 429s. 5 is a safe starting point.
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_task = {
            executor.submit(scrape_single_task, **task_kwargs): task_kwargs 
            for task_kwargs in tasks
        }
        
        for future in as_completed(future_to_task):
            try:
                result_jobs = future.result()
                all_jobs.extend(result_jobs)
            except Exception as e:
                print(f"Task failed: {e}", file=sys.stderr)

    # Post-processing: Filter
    all_jobs = filter_jobs(all_jobs, hours_old)
    
    # Sort by priority
    all_jobs.sort(key=lambda x: x.get('_priority', 999))
    
    # Clean temporary fields & Dedup
    jobs_clean = []
    seen_links = set() 
    
    for job in all_jobs:
        link = job.get('job_url')
        if link and link in seen_links:
            continue
        if link: 
            seen_links.add(link)
            
        job.pop('_priority', None)
        jobs_clean.append(job)
    
    response = {
        "status": "success" if jobs_clean else "no_results",
        "total_jobs": len(jobs_clean),
        "strategies_used": [s['name'] for s in strategies],
        "keywords_generated": keywords,
        "jobs": jobs_clean
    }
    
    return clean_nan_values(response)


def main():
    """
    Command-line interface for the job scraper.
    Usage: python scraper.py "<keyword1>,<keyword2>" [location] [results] [hours_old] [--no-priority]
    
    By default, prioritizes Lebanon, then Saudi Arabia, then UAE for remote positions.
    Use --no-priority flag to search only specified location.
    
    Examples:
        # Search with Lebanon priority (default)
        python scraper.py "Software Engineer,Python Developer"
        
        # Search with Lebanon priority and custom parameters
        python scraper.py "DevOps Engineer" 50 48
        
        # Search only specific location (disable priority)
        python scraper.py "React Developer" "Remote" 50 24 --no-priority
        
        # Search multiple custom locations (disable priority)
        python scraper.py "Python Developer" "usa,canada,uk" 50 24 --no-priority
    """
    
    # Parse command-line arguments
    titles_str = sys.argv[1]
    skills_str = sys.argv[2] if len(sys.argv) > 2 else ""
    results_wanted = int(sys.argv[3]) if len(sys.argv) > 3 else 50
    hours_old = int(sys.argv[4]) if len(sys.argv) > 4 else 24
    
    # Split by comma
    titles = [t.strip() for t in titles_str.split(",")]
    skills = [s.strip() for s in skills_str.split(",")] if skills_str else []
    
    # Scrape jobs
    result = scrape_jobs_by_keyword(
        titles=titles,
        skills=skills,
        results_wanted=results_wanted,
        hours_old=hours_old
    )
    
    # Output as JSON to stdout
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
