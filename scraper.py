import json
import sys
from typing import List, Optional
from jobspy import scrape_jobs
import pandas as pd
import numpy as np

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


def scrape_jobs_by_keyword(
    keywords: List[str],
    location: str = "Remote",
    results_wanted: int = 50,
    hours_old: int = 24,
    site_names: Optional[List[str]] = None,
    prioritize_lebanon: bool = True
) -> dict:
    """
    Scrape jobs with option to prioritize Lebanon and Gulf remote positions.
    
    Args:
        keywords: List of job keywords to search
        location: Primary location to search (can be comma-separated for multiple)
        results_wanted: Number of results per keyword per location
        hours_old: Filter jobs posted within this many hours
        site_names: List of job sites to scrape
        prioritize_lebanon: If True, searches Lebanon first, then Gulf remote jobs
    """
    
    if site_names is None:
        site_names = ["linkedin", "indeed","glassdoor", "zip_recruiter", "google"]
    
    # If prioritize_lebanon is True, override location with priority locations
    if prioritize_lebanon:
        priority_locations = ["lebanon", "saudi arabia", "united arab emirates"]
        search_locations = priority_locations
        print("Prioritizing Lebanon, then Gulf countries (Saudi Arabia, UAE) for remote positions", file=sys.stderr)
    else:
        # Parse multiple locations from comma-separated string
        search_locations = [loc.strip() for loc in location.split(",")]
    
    all_jobs = []
    location_priority = {}  # Track which location each job came from
    
    for loc_index, search_location in enumerate(search_locations):
        # Validate location
        is_valid, normalized_location = validate_location(search_location)
        if not is_valid:
            print(f"Skipping invalid location: '{search_location}'", file=sys.stderr)
            continue
        
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"Searching in: {normalized_location}", file=sys.stderr)
        print(f"{'='*60}", file=sys.stderr)
        
        for keyword in keywords:
            try:
                print(f"Scraping jobs for keyword: {keyword} in {normalized_location}", file=sys.stderr)
                
                jobs_df = scrape_jobs(
                    site_name=site_names,
                    search_term=keyword,
                    location=normalized_location,
                    results_wanted=results_wanted,
                    hours_old=hours_old
                )
                
                if not jobs_df.empty:
                    # Fill NaN values with None before converting to dict
                    jobs_df = jobs_df.where(pd.notna(jobs_df), None)
                    
                    # Convert DataFrame to list of dictionaries
                    jobs_list = jobs_df.to_dict(orient="records")
                    
                    # Clean any remaining NaN values and add location priority
                    for job in jobs_list:
                        job = clean_nan_values(job)
                        # Add metadata for sorting
                        job['_search_location'] = normalized_location
                        job['_location_priority'] = loc_index
                        all_jobs.append(job)
                    
                    print(f"Found {len(jobs_list)} jobs for '{keyword}' in {normalized_location}", file=sys.stderr)
                else:
                    print(f"No jobs found for '{keyword}' in {normalized_location}", file=sys.stderr)
            
            except ValueError as e:
                error_msg = str(e)
                if "Invalid country" in error_msg or "Valid countries" in error_msg:
                    print(f"Error scraping jobs for '{keyword}': Invalid location '{normalized_location}'", file=sys.stderr)
                else:
                    print(f"Error scraping jobs for '{keyword}': {error_msg}", file=sys.stderr)
                continue
            except Exception as e:
                print(f"Error scraping jobs for '{keyword}': {str(e)}", file=sys.stderr)
                continue
    
    # Sort jobs by location priority (Lebanon first, then Saudi, then UAE)
    all_jobs.sort(key=lambda x: x.get('_location_priority', 999))
    
    # Remove the temporary sorting fields
    for job in all_jobs:
        search_loc = job.pop('_search_location', None)
        job.pop('_location_priority', None)
    
    # Final cleanup of the entire response
    response = {
        "status": "success" if all_jobs else "no_results",
        "total_jobs": len(all_jobs),
        "keywords": keywords,
        "location": ", ".join(search_locations) if prioritize_lebanon else location,
        "jobs": all_jobs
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
    
    if len(sys.argv) < 2:
        print("Usage: python scraper.py \"<keyword1>,<keyword2>\" [location] [results] [hours_old] [--no-priority]", file=sys.stderr)
        print("\nBy default, searches Lebanon first, then Saudi Arabia and UAE", file=sys.stderr)
        print("Use --no-priority to search only specified location", file=sys.stderr)
        sys.exit(1)
    
    # Check for --no-priority flag
    prioritize_lebanon = "--no-priority" not in sys.argv
    if not prioritize_lebanon:
        sys.argv.remove("--no-priority")
    
    # Parse command-line arguments
    keywords_str = sys.argv[1]
    location = sys.argv[2] if len(sys.argv) > 2 else "Remote"
    results_wanted = int(sys.argv[3]) if len(sys.argv) > 3 else 50
    hours_old = int(sys.argv[4]) if len(sys.argv) > 4 else 24
    
    # Split keywords by comma
    keywords = [k.strip() for k in keywords_str.split(",")]
    
    # Scrape jobs
    result = scrape_jobs_by_keyword(
        keywords=keywords,
        location=location,
        results_wanted=results_wanted,
        hours_old=hours_old,
        prioritize_lebanon=prioritize_lebanon
    )
    
    # Output as JSON to stdout
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
