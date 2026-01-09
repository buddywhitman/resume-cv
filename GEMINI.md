# Project Context: Resume & Application Tracker

## Overview
This repository serves as a central hub for managing professional profiles (Resumes/CVs) and tracking job applications, research opportunities, and educational pursuits across various domains (Software, Hardware, AI, Finance, etc.).

It contains LaTeX source files for generating high-quality PDF resumes and a structured directory system for organizing application materials for specific companies and institutions.

## Key Files

### Resume Sources
*   **`software-resume.tex`**: The LaTeX source code for the Software Engineering focused resume. Contains sections for Technical Skills, Experience (SDE, Applied AI), Education, and Projects.
*   **`hardware-resume.tex`**: The LaTeX source code for the Hardware Engineering focused resume.
*   **`*.pdf`** (e.g., `software-resume.pdf`, `hardware-resume.pdf`): The compiled output files ready for distribution.

### Configuration
*   **`.gitattributes`**: Git configuration file.
*   **`LICENSE`**: Licensing information for the repository.

## Directory Structure
The repository uses a categorized folder structure to organize potential and active application targets. These directories may contain specific application materials (cover letters, tailored resumes) or serve as a tracking system.

*   **`ai/`**: AI/ML focused companies (e.g., `openai`, `anthropic`, `scale`).
*   **`software/`**: General software engineering companies.
*   **`hardware/`, `embedded/`**: Hardware and embedded systems companies.
*   **`finance/`**: Financial institutions and fintech companies.
*   **`bounty/`**: Bug bounty programs (e.g., `hackerone`, `bugcrowd`).
*   **`boards-vetted/`**: Job boards and recruitment platforms.
*   **`bschools/`, `postgrad/`**: Business schools and postgraduate research opportunities.
*   **`research-govt/`**: Research labs and government organizations.
*   **`skills/`**: Likely contains skill-specific notes or portfolio items.

## Usage

### Building Resumes
To compile the resumes, you need a LaTeX distribution installed (e.g., TeX Live, MiKTeX).
Run the following command in the terminal:

```bash
pdflatex software-resume.tex
pdflatex hardware-resume.tex
```

### Application Tracking
Use the categorized directories to store materials relevant to specific applications.
*   **New Application:** Create a folder or use an existing one under the relevant category (e.g., `ai/new-company`).
*   **Materials:** Store tailored resumes, cover letters, and notes within the company's folder.
