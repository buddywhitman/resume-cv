# Infineon · Young Graduate Trainee (Bangalore BTP) · HRC1902607
Posted 24 Nov 2026, updated 25 Nov 2026. Apply: https://jobs.infineon.com/careers/job/563808972429077 (Infineon's portal: sign-in and résumé upload).
Posting facts: department "ES ICW ENG WFS SW" (embedded software for Infineon's IoT / wireless line), Research & Development, **on-site**, **Duration: Temporary**, **Join as: Graduate**, total experience 0-2 years, ECE or CS/IT background.

## Read this before anything else: the gate said NO, and why I prepared it anyway
- `jobhunt/eligibility.py` rejected it as an "in-office internship" because "Trainee" in the title matches its internship words. Your rule is: in-office from May 2027 only for permanent roles; no internships from then.
- The posting says "Join as Graduate" and "Temporary", 0-2 years: a **fixed-term graduate programme**, not a university internship. But it is **not permanent**. I do not know its length or whether it converts. You asked for this role directly, so I forced the packet (`--force`, note recorded on the job). Whether it fits your rule is your decision; nothing is applied.
- "Graduate" means a finished degree: you graduate July 2027, so this is a start after July. The posting shows no closing date; ask whether it is a rolling requisition or a 2027 cohort.
- No pay in the posting, and I found no public pay for this programme. Do not assume it is anywhere near the figures you quoted for SimForge.

## Questions that decide whether it is worth it (put these to Swati Gupta first)
1. Duration of the contract, and the conversion path to a permanent role: how many trainees converted last cohort?
2. Earliest start date and the cohort timeline (you graduate July 2027).
3. Compensation band for the programme.
4. Which team and product line: Wi-Fi / Bluetooth connectivity firmware, or something else under "ICW".

## The team (what I could confirm)
- Infineon IoT Compute & Wireless builds the AIROC Wi-Fi/Bluetooth connectivity products and the software around them (Infineon's own AIROC pages: "common software framework across Android, Linux, RTOS platforms", ModusToolbox tooling). The posting says the team works on RTOS and Linux-based IoT products for leading customers named as Google, Amazon and OpenAI.
- Earlier Bangalore "Young Graduate Trainee" listings (2025-26) describe embedded software and Bluetooth validation, firmware, and Python automation, 0-1 year. These come from job-site summaries, not from Infineon pages, so treat them as context only.
- I could not confirm the team's size, its manager, or its engineers by name from public pages.

## People
- **Swati Gupta**: named at the foot of this posting and listed as the contact on several Infineon India postings (a search summary of Infineon's own job PDFs gave swati.gupta@infineon.com; I could not open those PDFs myself, so confirm the address on the portal or LinkedIn). She is the recruiter, not an engineer: the first message goes to her, as you asked.
- people_todo: LinkedIn, company "Infineon", location "Bengaluru", keywords "Wi-Fi" OR "Bluetooth" OR "AIROC" OR "embedded" OR "ModusToolbox", title "Engineer" or "Manager" (the team lead). LinkedIn, school "Manipal Institute of Technology", company "Infineon", Bengaluru (alumni referral).

## Fit (career-kb ids, in the order of the posting's asks)
- Embedded C, RTOS, project experience: exp-solarmobil.13 (STM32H7 ECU on FreeRTOS), .03 (display firmware, FreeRTOS queues), .15 (FreeRTOS-TouchGFX init race, fix adopted upstream).
- Device drivers: 40+ CAN sensor drivers (exp-solarmobil.13), ESP32 DMA drivers (exp-krop.01).
- Raspberry Pi / PICO / ESP32 / STM32: exp-sp-robotics.01 (Raspberry Pi, Arduino, ESP32), exp-solarmobil.01 (Raspberry Pi 5), exp-krop.01 (ESP32), exp-solarmobil (STM32). No Raspberry Pi PICO work on file.
- OS and CPU concepts: custom Cortex-A53 bootloader on a Raspberry Pi 3B+ (exp-sp-robotics.01), RV32I core in Verilog (proj-risc-v.01).
- TCP/IP and networking: AF_XDP/eBPF ingress for UDP (proj-hft.02), XBee telemetry with framing and CRC (exp-solarmobil.17), a Linux server running production (exp-guaq.41).
- Security tasks: OAuth consent-phishing fix (exp-guaq.10). Thin for an embedded-security ask: no secure-boot, crypto or TrustZone work on file. Your CTF write-ups (Cryptonite taskphase, OverTheWire Bandit) are dormant in career-kb and not on the page.

## Gaps (do not claim)
Wi-Fi/Bluetooth stack or firmware work, Linux kernel or driver work (your kernel contributions are not done yet, per answers.yaml), Zephyr/ModusToolbox, secure embedded, PICO.

## People found 2026-12-22 (public sources; replaces the people_todo above)
- **Prashant Kota**, Director Software Engineering (WiFi), Infineon, Bengaluru. Source: LinkedIn: https://linkedin.com/in/prashant-kota-35827910 (title shown in search; confirm still current). Team match with department ES ICW ENG WFS SW is likely but unconfirmed.
- **Shripathi Prabhu**, Senior SW Project Manager, ICW products (Wi-Fi 6/6E, Bluetooth 5.3), Infineon Bengaluru. Source: LinkedIn: https://linkedin.com/in/Shripathi-prabhu-pmp%C2%AE-ipma-c%C2%AE-79197b16 (profile dated 2025-07; Bengaluru, ICW products).
