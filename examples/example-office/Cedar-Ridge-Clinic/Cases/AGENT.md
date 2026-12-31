# AGENT.md: Cedar Ridge Orthopedic & Sports Clinic (invented clinic folder, not a patient case)
## What this is
Clinic-wide rules for outpatient orthopedic and sports medicine administrative cases (intake, prior authorization, pre-visit prep). One folder per case, named by case code, initials, and short administrative type.
## Who it is for
Dr. Elena Vance, MD (orthopedic surgery, invented). Dr. Marcus Thorne, MD (sports medicine, invented). K. Patel, practice manager (invented). J. Morales, intake and prior-auth coordinator (invented).
## Where things are
Case index (codes and MRNs only): case-log.csv. Blank templates and payer policy originals: ../Library/. Incoming packets: ../Intake/. Restricted identity cross-reference stays outside this folder in the clinic EHR.
## Decisions
2026-09-15 K. Patel: no patient full names or diagnoses in folder names, file names, case-log.csv, or AGENT.md.
2026-09-15 Dr. Elena Vance: nothing is submitted to a payer or released externally without supervising clinician review and explicit yes.
2026-09-15 K. Patel: closed cases are marked done in AGENT.md, PLAN.md, and case-log.csv; never delete a case folder or its papers.
