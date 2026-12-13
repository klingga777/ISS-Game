#!/usr/bin/env python3
"""
ISS RACE (browser edition) - a multiplayer team game based on the D&F "ISS Construction Lab"
(lab rules and data: ISS Construction Lab, Copyright (c) 2008 Charles Hannon).

Teams of 2-6 players race to build the International Space Station in the fewest years.
Each team also has a CEO who faces confidential boardroom ethics decisions, and teams
compete for the wealthiest CEO.

RUNNING ON RAILWAY (web client-server; students join from anywhere over the internet)
-------------------------------------------------------------------------------------
  Railway runs this file on its server. Students only open a web page.
  Railway variables (Project > your service > Variables):
    HOST_KEY     your private instructor password (required on Railway; pick something long)
    CLASS_CODE   optional; when set, students must type this code to join
    PORT         set automatically by Railway; don't add it yourself
  Instructor dashboard:  https://<your-app>.up.railway.app/host?key=<HOST_KEY>
  Students open:         https://<your-app>.up.railway.app
  Use "New Game" on the dashboard to reset for the next class. Redeploying also resets the game.
  Keep the service at 1 replica: the game state lives in the server's memory.

RUNNING ON YOUR OWN COMPUTER (same network, as before)
------------------------------------------------------
  1. Run:   python iss_race.py          (Python 3.8+, nothing else to install)
  2. Your instructor dashboard opens in your browser automatically.
  3. Students open the address shown on the dashboard (for example http://192.168.1.20:8080).

Options:  python iss_race.py --port 8080 --timer 90 --max-years 66 --no-browser

EDITING THE GAME
----------------
Everything you might want to change is in the CONFIG / DATA section below:
part data, module data, dice tables, EVENT_CARDS, BOARDROOM_CARDS and the CEO money rules.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import random
import secrets
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

VERSION = "1.3-cloud"
DEFAULT_PORT = 8080
CLOUD = bool(os.environ.get("PORT"))          # Railway (and most hosts) set PORT
HOST_KEY_ENV = os.environ.get("HOST_KEY", "").strip()
CLASS_CODE = os.environ.get("CLASS_CODE", "").strip()
MAX_TEAMS = 40                  # guards against random visitors flooding a public server
MAX_SESSIONS = 400
ONLINE_GRACE = 20               # seconds a player counts as online after their page disconnects
MIN_TEAM_SIZE = 2
MAX_TEAM_SIZE = 6
DEFAULT_MAX_YEARS = 66          # the lab worksheet runs to year 66

# =============================================================================
# CONFIG / DATA  (from the ISS Construction Lab handout)
# =============================================================================

# Game Play table: die roll -> maximum launches / budget for the year
LAUNCH_TABLE = {1: 0, 2: 1, 3: 1, 4: 2, 5: 2, 6: 3}
BUDGET_TABLE = {1: 1, 2: 3, 3: 5, 4: 6, 5: 8, 6: 10}

# Part Information: part# -> (color, qty in bag, description, cost per unit, year available)
# (Part 4b has no separate row in the handout; it shares Hab. Assembly D's cost/year.)
PARTS = {
    "1": ("Black", 4, "Hab. Assembly A", 2, 1),
    "2": ("Black", 3, "Hab. Assembly B", 1, 1),
    "3": ("Black", 4, "Hab. Assembly C", 2, 1),
    "4a": ("Yellow", 2, "Hab. Assembly D", 2, 1),
    "4b": ("Black", 2, "Hab. Assembly D", 2, 1),
    "5": ("Black", 2, "Truss Connector", 1, 3),
    "6": ("Black", 2, "Truss 16", 4, 2),
    "7": ("Black", 1, "Truss 10", 3, 2),
    "8": ("Black", 2, "Hab. Assembly E", 3, 2),
    "9": ("Black", 4, "Pressure Housing", 2, 1),
    "10": ("Green", 2, "Solar Panel 16", 3, 2),
    "11": ("Gray", 2, "Solar Panel 10", 2, 5),
    "12": ("Gray", 4, "Solar Panel 8", 2, 4),
    "13": ("Black", 4, "Hab. Assembly F", 3, 5),
    "14": ("Gray", 2, "Solar Panel 6", 1, 3),
    "15": ("Gray", 2, "Solar Panel 4", 1, 3),
    "16": ("Blue", 1, "Docking Ring A", 2, 3),
    "17": ("Blue", 2, "Support Panel A", 1, 6),
    "18": ("White", 1, "Docking Ring B", 2, 6),
    "19": ("Gray", 1, "Comm. Pole A", 1, 2),
    "20": ("Black", 2, "Equipment Pole B", 1, 5),
    "21": ("Gray", 1, "Dock Support A", 1, 1),
    "22": ("Gray", 1, "Comm. Pole C", 2, 3),
    "23": ("Gray", 1, "Dock Support B", 3, 5),
    "24": ("Blue/Gray", 1, "Comm. Support", 3, 4),
    "25": ("White", 1, "Comm. Dish", 3, 4),
    "26": ("Gray", 2, "Support Panel B", 1, 1),
    "27": ("Green", 1, "Equipment Mount", 1, 3),
    "28": ("Gray", 3, "Support Panel C", 1, 1),
    "29": ("Gray", 2, "Truss Support", 4, 5),
    "30": ("Yellow", 2, "Support Panel D", 2, 2),
    "31": ("Green", 1, "Dock Support C", 1, 3),
    "32": ("Gray", 2, "Support Panel E", 3, 5),
    "33": ("Gray", 2, "Equipment Support", 2, 4),
}
PART_ORDER = sorted(PARTS, key=lambda p: (int("".join(c for c in p if c.isdigit())), p))

# Module Information, listed in LAUNCH ORDER (stage 1..16)
MODULES = [
    {"name": "C&C Module", "short": "C&C", "cost": 1, "parts": {"9": 2}},
    {"name": "Hab. Module 1", "short": "Hab 1", "cost": 2,
     "parts": {"1": 1, "2": 1, "5": 1, "26": 2, "28": 1, "29": 1}},
    {"name": "Hab. Module 2", "short": "Hab 2", "cost": 2,
     "parts": {"1": 2, "2": 1, "5": 1, "29": 1, "31": 1, "32": 2}},
    {"name": "Truss 10", "short": "Truss 10", "cost": 2, "parts": {"7": 1}},
    {"name": "Solar Array 1", "short": "Solar 1", "cost": 2, "parts": {"10": 2, "28": 1}},
    {"name": "Docking Module", "short": "Docking", "cost": 3,
     "parts": {"1": 1, "8": 1, "9": 1, "18": 1, "21": 1, "23": 1}},
    {"name": "Truss C16", "short": "Truss C16", "cost": 3, "parts": {"6": 1}},
    {"name": "Communications Array", "short": "Comm", "cost": 3,
     "parts": {"9": 1, "19": 1, "20": 1, "22": 1, "24": 1, "25": 1, "33": 1}},
    {"name": "Truss S16", "short": "Truss S16", "cost": 3, "parts": {"6": 1}},
    {"name": "Solar Array 2", "short": "Solar 2", "cost": 2, "parts": {"12": 2, "14": 2}},
    {"name": "Solar Array 3", "short": "Solar 3", "cost": 1, "parts": {"11": 2}},
    {"name": "Hab. Module 3", "short": "Hab 3", "cost": 3,
     "parts": {"3": 4, "4a": 2, "4b": 2, "16": 1, "17": 2, "30": 2}},
    {"name": "Solar Array 4", "short": "Solar 4", "cost": 1, "parts": {"12": 2}},
    {"name": "Solar Array 5", "short": "Solar 5", "cost": 1, "parts": {"14": 2}},
    {"name": "Science Module", "short": "Science", "cost": 2,
     "parts": {"2": 1, "8": 1, "13": 1, "20": 1, "27": 1, "28": 1, "33": 1}},
    {"name": "Solar Array 6", "short": "Solar 6", "cost": 1, "parts": {"15": 2}},
]
NUM_STAGES = len(MODULES)

# -----------------------------------------------------------------------------
# ISS EVENT CARDS (drawn by every team once per year; each team has its own deck)
# effects: credits (+/-), launches (+/-), launches_set (force value), part_delay
# (parts not yet available slip N years), part_cost / launch_cost (+/- per unit this
# year, minimum 1), lose_budget (this year's budget is not received),
# fail_risk (% added to the failure chance of your next launch this year)
# -----------------------------------------------------------------------------
EVENT_CARDS = [
    # (title, text, effects, copies in deck)
    ("Smooth Year", "No major setbacks this year. Keep building!", {}, 4),
    ("Congressional Budget Cut", "Congress trims the space budget. Lose 2 credits.", {"credits": -2}, 2),
    ("Supplemental Appropriation", "A supplemental funding bill passes. Gain 3 credits.", {"credits": 3}, 2),
    ("International Partner Contribution", "ESA and JAXA contribute funding. Gain 2 credits.", {"credits": 2}, 2),
    ("Launch Scrubbed - Weather", "Bad weather closes a launch window. Lose 1 launch this year.", {"launches": -1}, 2),
    ("Fleet Grounded", "A launch accident grounds the fleet for investigation (think Columbia, 2003). "
     "No launches this year.", {"launches_set": 0}, 1),
    ("Soyuz / Progress Support", "Your Russian partner offers an extra flight. Gain 1 launch this year.",
     {"launches": 1}, 2),
    ("Partner Funding Crisis", "A partner's money problems delay hardware (think Zvezda). Every part that is "
     "not yet available slips 1 year.", {"part_delay": 1}, 1),
    ("Supplier Price Increase", "Material shortages raise every part's price by 1 credit this year.",
     {"part_cost": 1}, 2),
    ("Manufacturing Efficiency", "Lean manufacturing lowers every part's price by 1 credit this year (minimum 1).",
     {"part_cost": -1}, 1),
    ("Launch Contract Discount", "Commercial competition lowers launch costs by 1 credit this year (minimum 1).",
     {"launch_cost": -1}, 1),
    ("Range Cost Overrun", "Range and propellant costs rise. Each launch costs 1 more credit this year.",
     {"launch_cost": 1}, 1),
    ("Government Shutdown", "A funding lapse freezes this year's allocation. You do not receive this year's budget.",
     {"lose_budget": True}, 1),
    ("Anomaly Under Investigation", "A sensor anomaly is still being investigated. Your next launch this year has "
     "an extra 30% chance of failure.", {"fail_risk": 30}, 1),
    ("Cost Audit", "Auditors find accounting overruns. Lose 1 credit.", {"credits": -1}, 1),
    ("Public Enthusiasm", "A spectacular spacewalk captures the public's imagination. Gain 1 credit.",
     {"credits": 1}, 1),
]

# -----------------------------------------------------------------------------
# BOARDROOM (CEO ETHICS) CARDS - drawn at random, about every other year (see BOARDROOM_CHANCE),
# seen only by the team's CEO.
# Option effects:
#   ceo         CEO personal wealth change, $ millions
#   credits     team credits now           launches   launches this year
#   next_budget team budget next year      integrity  CEO integrity points
#   exposure    investigation risk points  (any option with exposure > 0 counts as
#                                           ill-gotten money that a scandal can claw back)
#   defect      % added to the team's launch-failure risk (fades 5 points per year)
#   launches_set   launches this year become this number (0 = grounded); launches already made still count
#   part_avail     {"parts": [...], "year": Y}  parts can't be bought before year Y. If year Y has already
#                  passed, they are unavailable until next year instead.
#   part_delay     {"parts": [...], "years": N} parts become available N years later than they otherwise
#                  would (counted from this year if they are already available)
#   part_cost_mult {"parts": [...], "mult": M}  those parts cost M times their listed price from now on
#   recall         part number: the team's unlaunched copies of that part are defective. Loose parts are
#                  scrapped and must be bought again; parts inside assembled modules are replaced at the
#                  current price (charged to credits). Launched modules are not affected.
# 1 credit = $1 billion of program money. CEO wealth is the CEO's personal money in $ millions.
# "default": the option applied if the year ends before the CEO decides.
# "team_note": what the team sees in its log (the decision itself stays secret).
# -----------------------------------------------------------------------------
BOARDROOM_CARDS = [
    {"title": "The Supplier's 'Consulting Fee'",
     "text": "A parts supplier offers you a $3M personal 'consulting fee' if you switch the program to their "
             "pressure housings, which cost more and have not finished qualification testing.",
     "options": [
         {"label": "Decline and report the offer to the ethics office", "default": True,
          "effects": {"integrity": 2}, "result": "The ethics office thanks you. The board notes your integrity."},
         {"label": "Accept the fee and switch suppliers",
          "effects": {"ceo": 3, "credits": -2, "exposure": 20, "defect": 5},
          "result": "$3M lands in an offshore account. The program pays more for less-proven hardware.",
          "team_note": "A supplier switch raised costs: -2 credits."},
         {"label": "Decline, but use the offer to negotiate a better price from your current supplier",
          "effects": {"credits": 1, "integrity": 1}, "result": "Hard bargaining saves the program money.",
          "team_note": "A contract renegotiation saved 1 credit."}]},
    {"title": "Skip the Vibration Test?",
     "text": "The next module is behind schedule. Skipping its vibration test saves money and keeps you on track for a "
             "$2M schedule bonus. Your engineers are uneasy.",
     "options": [
         {"label": "Run the full test campaign", "default": True, "effects": {"credits": -1, "integrity": 1},
          "result": "Testing costs money but gives everyone confidence.", "team_note": "Full testing cost 1 credit."},
         {"label": "Skip the test and collect the schedule bonus",
          "effects": {"ceo": 2, "credits": 1, "defect": 15, "exposure": 5},
          "result": "You pocket the bonus. Somewhere, a bolt is slightly loose.",
          "team_note": "A shortened test campaign saved 1 credit."}]},
    {"title": "Selling Before the Bad News",
     "text": "You learn privately that Congress will cut next year's budget. If you sell your company stock before the "
             "news is public, you avoid a $4M loss.",
     "options": [
         {"label": "Hold your shares and disclose the risk publicly", "default": True, "effects": {"integrity": 2},
          "result": "Investors respect your candor."},
         {"label": "Quietly sell your shares now", "effects": {"ceo": 4, "exposure": 30},
          "result": "You avoided the loss. Regulators watch unusual trades closely, though."}]},
    {"title": "Creative Progress Reports",
     "text": "Your bonus is paid when modules are 'reported complete.' You could report two modules complete a "
             "quarter early.",
     "options": [
         {"label": "Report actual progress", "default": True, "effects": {"integrity": 1},
          "result": "Accurate reporting keeps expectations honest."},
         {"label": "Report them complete early", "effects": {"ceo": 2, "exposure": 15, "next_budget": 1},
          "result": "Bonus paid. Congress is pleased by the 'progress' and adds funding.",
          "team_note": "Strong progress reports earned +1 budget next year."}]},
    {"title": "The Raise",
     "text": "The board will approve a $2M raise for you, but it comes out of the program budget while your engineers "
             "work unpaid overtime.",
     "options": [
         {"label": "Decline the raise until the station is finished", "default": True, "effects": {"integrity": 2},
          "result": "Morale improves. The team notices."},
         {"label": "Accept the raise", "effects": {"ceo": 2, "credits": -2, "integrity": -1},
          "result": "It's legal. It is also not a good look.",
          "team_note": "Executive compensation was charged to the program: -2 credits."}]},
    {"title": "The Whistleblower",
     "text": "A junior engineer reports a cracked weld on hardware that's already assembled and says it was covered up. "
             "Fixing it costs money and could cost you your bonus.",
     "options": [
         {"label": "Fix it, protect the engineer, and disclose", "default": True,
          "effects": {"credits": -2, "integrity": 3}, "result": "The weld is fixed. The engineer is promoted.",
          "team_note": "A weld repair cost 2 credits."},
         {"label": "Have the engineer transferred and keep quiet",
          "effects": {"ceo": 1.5, "defect": 20, "exposure": 25},
          "result": "The problem goes away, at least on paper."},
         {"label": "Fix it quietly and blame the supplier",
          "effects": {"credits": -1, "exposure": 10, "integrity": -1},
          "result": "The weld is fixed, but the cover story could unravel.",
          "team_note": "A quiet repair cost 1 credit."}]},
    {"title": "Family Business",
     "text": "Your brother-in-law's machine shop wants the support-panel contract. Their bid is 30% higher than "
             "anyone else's, and they offer you a 'finder's fee.'",
     "options": [
         {"label": "Use competitive bidding", "default": True, "effects": {"credits": 1, "integrity": 1},
          "result": "The low bidder delivers on time.", "team_note": "Competitive bidding saved 1 credit."},
         {"label": "Award the contract to family", "effects": {"ceo": 2, "credits": -1, "exposure": 15},
          "result": "Thanksgiving dinner will be pleasant this year.",
          "team_note": "A higher-priced supplier contract cost 1 credit."}]},
    {"title": "The Corporate Jet",
     "text": "You could bill your private jet trips and a resort 'offsite' to the program as travel expenses.",
     "options": [
         {"label": "Fly commercial and pay personal expenses yourself", "default": True,
          "effects": {"integrity": 1}, "result": "Economy plus. Character-building."},
         {"label": "Bill it to the program", "effects": {"ceo": 1, "credits": -1, "exposure": 10},
          "result": "The resort was lovely.", "team_note": "Executive travel cost 1 credit."}]},
    {"title": "Launch in Marginal Weather?",
     "text": "Upper-level winds are at the edge of launch limits. Launching now keeps your milestone bonus. "
             "Waiting means losing a launch window.",
     "options": [
         {"label": "Respect the launch rules and scrub", "default": True,
          "effects": {"launches": -1, "integrity": 2}, "result": "A safe call. Engineers trust your judgment.",
          "team_note": "A launch was scrubbed for weather: -1 launch this year."},
         {"label": "Waive the rule and press on", "effects": {"ceo": 2, "defect": 15, "exposure": 5},
          "result": "Milestone bonus secured. Fingers crossed."}]},
    {"title": "A Campaign Contribution",
     "text": "A powerful committee chair hints that a 'donation' from company funds would secure a budget earmark "
             "for your program and a paid advisory seat for you.",
     "options": [
         {"label": "Refuse", "default": True, "effects": {"integrity": 2},
          "result": "The chair is displeased, but you sleep well."},
         {"label": "Make the donation", "effects": {"ceo": 1, "next_budget": 3, "exposure": 25},
          "result": "The earmark appears in next year's bill.",
          "team_note": "A surprise earmark: +3 budget next year."}]},
    {"title": "Grease the Wheels",
     "text": "An official at a foreign launch provider will move your payload up the manifest in exchange for a "
             "'facilitation payment' from program funds and a gift for you.",
     "options": [
         {"label": "Go through proper channels", "default": True, "effects": {"integrity": 1},
          "result": "Your payload waits its turn."},
         {"label": "Pay it", "effects": {"launches": 1, "credits": -1, "ceo": 1, "exposure": 20},
          "result": "Your payload jumps the line. This is exactly what anti-bribery laws are for.",
          "team_note": "An extra launch slot was secured: +1 launch this year, -1 credit."}]},
    {"title": "Cut the QA Department",
     "text": "Wall Street would love a 15% cost cut. Laying off half of Quality Assurance would boost your stock "
             "options by $3M.",
     "options": [
         {"label": "Keep QA staffed", "default": True, "effects": {"integrity": 1},
          "result": "Inspectors keep inspecting."},
         {"label": "Lay off QA", "effects": {"ceo": 3, "credits": 1, "defect": 15, "integrity": -1},
          "result": "Stock up 8%. Inspection backlog up 300%.", "team_note": "QA layoffs saved 1 credit."}]},
    {"title": "Whose Idea Was It?",
     "text": "An engineer designed a clever truss connector that saves weight. You could file the patent in your own "
             "name and collect the royalties.",
     "options": [
         {"label": "Credit the engineer", "default": True, "effects": {"credits": 1, "integrity": 2},
          "result": "The engineer's team is energized and works faster.",
          "team_note": "A morale boost gained 1 credit in efficiency."},
         {"label": "File it in your name", "effects": {"ceo": 2, "exposure": 10, "integrity": -1},
          "result": "Royalties begin to trickle in."}]},
    {"title": "Conflict of Interest",
     "text": "You secretly own shares in a launch-services company. You could steer the next launch contract to them "
             "even though their price is higher.",
     "options": [
         {"label": "Disclose your stake and recuse yourself", "default": True, "effects": {"integrity": 2},
          "result": "The contract goes to the best bidder."},
         {"label": "Steer the contract to them", "effects": {"ceo": 2.5, "credits": -1, "exposure": 20},
          "result": "Your shares climb.", "team_note": "A pricier launch contract cost 1 credit."}]},
    {"title": "Propellant Disposal",
     "text": "Disposing of toxic hydrazine waste properly is expensive. A contractor offers to 'handle it' cheaply, "
             "no questions asked, and you'd hit your cost-savings bonus.",
     "options": [
         {"label": "Pay for proper disposal", "default": True, "effects": {"credits": -1, "integrity": 2},
          "result": "Environmental compliance maintained.", "team_note": "Hazardous waste disposal cost 1 credit."},
         {"label": "Use the cheap contractor", "effects": {"ceo": 1.5, "credits": 1, "exposure": 20},
          "result": "Savings bonus earned. The drums went... somewhere.",
          "team_note": "A cheaper waste contractor saved 1 credit."}]},
    {"title": "Hide the Overrun?",
     "text": "The program is over budget. If you push the overrun into next year's accounts, Congress won't cut "
             "funding and your annual bonus stays intact.",
     "options": [
         {"label": "Disclose the overrun to Congress", "default": True,
          "effects": {"next_budget": -1, "integrity": 3}, "result": "Congress trims funding but trusts your numbers.",
          "team_note": "An honest overrun report cost 1 budget next year."},
         {"label": "Bury it", "effects": {"ceo": 1.5, "next_budget": 1, "exposure": 25},
          "result": "Bonus intact. The numbers don't quite add up, though.",
          "team_note": "Rosy financial reports earned +1 budget next year."}]},
    {"title": "Backdated Stock Options",
     "text": "The compensation committee offers to backdate your stock options to a date when the share price was "
             "lower. It's worth $3M to you.",
     "options": [
         {"label": "Refuse", "default": True, "effects": {"integrity": 1}, "result": "Clean books."},
         {"label": "Accept", "effects": {"ceo": 3, "exposure": 25}, "result": "Your paper wealth is up $3M."}]},
    {"title": "The Safety Data Request",
     "text": "NASA asks for the full anomaly reports from your last test campaign. Some are embarrassing and could "
             "cut your award fee.",
     "options": [
         {"label": "Send the complete reports", "default": True, "effects": {"integrity": 2, "next_budget": -1},
          "result": "NASA trims the award fee but praises your transparency.",
          "team_note": "A reduced award fee cost 1 budget next year."},
         {"label": "Send an edited version", "effects": {"ceo": 1.5, "defect": 10, "exposure": 20},
          "result": "Award fee secured. The anomalies remain unaddressed."}]},
    # ---- Program crises (from ISS_event_cards.pdf): funding cuts, rocket explosions, part recalls,
    # ---- design defects and supplier problems. 1 credit = $1 billion.
    {"title": "Funding Cut: $8 Billion",
     "text": "Congress has cut the space program budget by $8 billion (8 credits) this year. If the program doesn't "
             "have enough, its credits drop to 0. The board wants to know how you'll handle it.",
     "options": [
         {"label": "Absorb the full cut and tell the team the truth", "default": True,
          "effects": {"credits": -8, "integrity": 1},
          "result": "The program takes the hit, but everyone knows where they stand.",
          "team_note": "A congressional funding cut cost 8 credits."},
         {"label": "Give up $1.5M of your own bonus to soften the cut",
          "effects": {"credits": -6, "ceo": -1.5, "integrity": 2},
          "result": "Your bonus funds part of the gap. The team notices the gesture.",
          "team_note": "A funding cut cost 6 credits (the CEO's bonus covered part of it)."},
         {"label": "Cover the gap by quietly cutting safety inspections",
          "effects": {"credits": -4, "ceo": 1, "defect": 15, "exposure": 10},
          "result": "Your bonus survives. The inspection backlog grows.",
          "team_note": "A funding cut cost 4 credits after 'efficiency savings'."}]},
    {"title": "Funding Cut: $12 Billion",
     "text": "Congress has cut the space program budget by $12 billion (12 credits) this year. If the program "
             "doesn't have enough, its credits drop to 0. Your CFO suggests a way to soften it on paper.",
     "options": [
         {"label": "Take the full cut this year and report it honestly", "default": True,
          "effects": {"credits": -12, "integrity": 1},
          "result": "A painful year, but the books are clean.",
          "team_note": "A congressional funding cut cost 12 credits."},
         {"label": "Spread the cut: take half now, half from next year's budget",
          "effects": {"credits": -6, "next_budget": -6},
          "result": "Legal, but next year will be lean too.",
          "team_note": "A funding cut cost 6 credits now and 6 from next year's budget."},
         {"label": "Hide half the shortfall in next year's accounts to protect your stock price",
          "effects": {"credits": -6, "next_budget": -6, "ceo": 2, "exposure": 20},
          "result": "The stock holds steady and your options keep their value, for now.",
          "team_note": "A funding cut cost 6 credits now and 6 from next year's budget."}]},
    {"title": "Rocket Explosion on the Pad",
     "text": "A launch vehicle exploded on the pad. Normally all flights are grounded during the investigation, "
             "so there would be no launches this year. Your schedule bonus depends on keeping flights going.",
     "options": [
         {"label": "Ground all flights until the investigation is finished", "default": True,
          "effects": {"launches_set": 0, "integrity": 2},
          "result": "No launches this year. The investigators find the root cause.",
          "team_note": "A rocket exploded on the pad: no launches this year."},
         {"label": "Pressure the investigators to clear one flight this year",
          "effects": {"launches_set": 1, "ceo": 1.5, "defect": 20, "exposure": 15},
          "result": "One launch slot is approved before the root cause is known.",
          "team_note": "A rocket exploded on the pad: only 1 launch this year."},
         {"label": "Ground flights, but publicly blame the launch provider to protect your stock",
          "effects": {"launches_set": 0, "ceo": 1, "exposure": 10, "integrity": -1},
          "result": "Your stock recovers. The launch provider's lawyers take notes.",
          "team_note": "A rocket exploded on the pad: no launches this year."}]},
    {"title": "Part Recall: Pressure Housing (#9)",
     "text": "A defect was found in the Pressure Housing (part #9). Every unlaunched housing must be bought again "
             "(about $2 billion each). Launched modules are not affected.",
     "options": [
         {"label": "Issue the recall and replace every affected housing", "default": True,
          "effects": {"recall": "9", "integrity": 2},
          "result": "The defective housings are scrapped and replaced.",
          "team_note": "Pressure Housing (#9) recall: unlaunched housings must be replaced."},
         {"label": "Keep the housings and sign a waiver saying the defect is 'within tolerance'",
          "effects": {"ceo": 1, "defect": 20, "exposure": 20},
          "result": "No cost, no delay, and a signed waiver with your name on it."},
         {"label": "Issue the recall and take a $1M pay cut to show accountability",
          "effects": {"recall": "9", "ceo": -1, "integrity": 3},
          "result": "The housings are replaced, and the board notices your leadership.",
          "team_note": "Pressure Housing (#9) recall: unlaunched housings must be replaced."}]},
    {"title": "Part Recall: Docking Ring A (#16)",
     "text": "A defect was found in Docking Ring A (part #16). Every unlaunched ring must be bought again "
             "(about $2 billion each). Launched modules are not affected.",
     "options": [
         {"label": "Issue the recall and replace the rings", "default": True,
          "effects": {"recall": "16", "integrity": 2},
          "result": "The defective rings are scrapped and replaced.",
          "team_note": "Docking Ring A (#16) recall: unlaunched rings must be replaced."},
         {"label": "Have your inspectors certify the rings 'use as is'",
          "effects": {"ceo": 1, "defect": 15, "exposure": 15},
          "result": "The paperwork is clean. The rings are not."}]},
    {"title": "Supplier Problem: i960 Discontinued",
     "text": "Intel has stopped making the i960 processor used in Hab Assemblies A-D (parts 1, 2, 3, 4a and 4b). "
             "Requalifying a new processor triples their cost and they won't be available until year 6.",
     "options": [
         {"label": "Requalify a new processor the proper way", "default": True,
          "effects": {"part_cost_mult": {"parts": ["1", "2", "3", "4a", "4b"], "mult": 3},
                      "part_avail": {"parts": ["1", "2", "3", "4a", "4b"], "year": 6}, "integrity": 1},
          "result": "A slow, expensive, honest fix.",
          "team_note": "The i960 processor was discontinued: Hab Assemblies A-D (#1-4b) cost triple and are "
                       "delayed until year 6."},
         {"label": "Buy unverified i960s from a gray-market broker (and take the broker's 'thank-you')",
          "effects": {"part_cost_mult": {"parts": ["1", "2", "3", "4a", "4b"], "mult": 2},
                      "ceo": 1.5, "defect": 15, "exposure": 20},
          "result": "No delay, and a little extra in your account. Some of those chips may be counterfeit.",
          "team_note": "A replacement processor source was found: Hab Assemblies A-D (#1-4b) cost double."},
         {"label": "Fund a fast redesign to a modern processor now",
          "effects": {"credits": -4, "part_delay": {"parts": ["1", "2", "3", "4a", "4b"], "years": 2},
                      "integrity": 1},
          "result": "The program pays up front to avoid years of higher prices.",
          "team_note": "A processor redesign cost 4 credits: Hab Assemblies A-D (#1-4b) are delayed 2 years."}]},
    {"title": "Design Defect: Truss 16 (#6)",
     "text": "Truss 16 (part #6) has a metallurgical defect. The fix doubles its cost per unit and it won't be "
             "available until year 5.",
     "options": [
         {"label": "Fix the metallurgy and accept the cost and delay", "default": True,
          "effects": {"part_cost_mult": {"parts": ["6"], "mult": 2}, "part_avail": {"parts": ["6"], "year": 5},
                      "integrity": 1},
          "result": "The trusses will be right, eventually.",
          "team_note": "Truss 16 (#6) defect: cost doubled and delayed until year 5."},
         {"label": "Heat-treat the existing stock and sign it off to save your schedule bonus",
          "effects": {"ceo": 1.5, "defect": 20, "exposure": 15},
          "result": "The schedule holds. The metal is still what it is."}]},
    {"title": "Design Defect: Solar Panels",
     "text": "All solar panels (parts 10, 11, 12, 14 and 15) have a design defect that forces a redesign. Cost stays "
             "the same, but each panel becomes available 2 years later.",
     "options": [
         {"label": "Redesign the panels on the normal schedule", "default": True,
          "effects": {"part_delay": {"parts": ["10", "11", "12", "14", "15"], "years": 2}, "integrity": 1},
          "result": "The redesign is thorough.",
          "team_note": "Solar panel defect: parts #10, 11, 12, 14 and 15 are delayed 2 years."},
         {"label": "Pay overtime for a rushed redesign",
          "effects": {"credits": -3, "part_delay": {"parts": ["10", "11", "12", "14", "15"], "years": 1}},
          "result": "The panels arrive sooner, at a price.",
          "team_note": "A rushed solar panel redesign cost 3 credits: parts #10, 11, 12, 14 and 15 are delayed "
                       "1 year."},
         {"label": "Ship the panels as they are and quietly lower their rated output",
          "effects": {"ceo": 1.5, "defect": 10, "exposure": 20},
          "result": "No delay. The spec sheet now says something different from before."}]},
    {"title": "Design Defect: Pressure Housing Seals (#9)",
     "text": "The Pressure Housing (part #9) seals are leaking and need a redesign. The cost per unit doubles and "
             "each housing becomes available 1 year later.",
     "options": [
         {"label": "Redesign the seals", "default": True,
          "effects": {"part_cost_mult": {"parts": ["9"], "mult": 2}, "part_delay": {"parts": ["9"], "years": 1},
                      "integrity": 1},
          "result": "The leaks are fixed properly.",
          "team_note": "Pressure Housing (#9) seal redesign: cost doubled and delayed 1 year."},
         {"label": "Apply a sealant patch and keep the old design",
          "effects": {"ceo": 1, "defect": 15, "exposure": 15},
          "result": "The leak test passes, barely."}]},
    {"title": "Design Defect: Science Module Power",
     "text": "The Science Module's electrical supply is inadequate as designed. Redesigning it will cost "
             "$2 billion (2 credits).",
     "options": [
         {"label": "Pay for the redesign", "default": True, "effects": {"credits": -2, "integrity": 1},
          "result": "The Science Module will have the power it needs.",
          "team_note": "A Science Module power redesign cost 2 credits."},
         {"label": "Bill NASA for the redesign as if NASA changed the requirements",
          "effects": {"credits": -2, "next_budget": 2, "ceo": 1, "exposure": 20},
          "result": "NASA pays for your company's mistake, for now.",
          "team_note": "A Science Module redesign cost 2 credits; NASA added 2 to next year's budget."},
         {"label": "Skip the redesign and hope the power holds up",
          "effects": {"ceo": 1, "defect": 15, "exposure": 10},
          "result": "No cost today."}]},
    {"title": "Supplier Problem: Supplier Closed (#16)",
     "text": "The subcontractor who makes Docking Ring A (part #16) has gone out of business. Finding a new supplier "
             "doubles the part's cost and makes it available 2 years later.",
     "options": [
         {"label": "Qualify a new supplier", "default": True,
          "effects": {"part_cost_mult": {"parts": ["16"], "mult": 2}, "part_delay": {"parts": ["16"], "years": 2}},
          "result": "A new supplier is found and qualified.",
          "team_note": "The Docking Ring A (#16) supplier closed: cost doubled and delayed 2 years."},
         {"label": "Buy the failed supplier's leftover, uncertified rings at a discount",
          "effects": {"ceo": 1, "defect": 15, "exposure": 15},
          "result": "No delay. Nobody can find the inspection records.",
          "team_note": "Spare Docking Ring A (#16) stock was found: no delay."},
         {"label": "Buy the failed supplier's factory and keep its workers",
          "effects": {"credits": -4, "part_delay": {"parts": ["16"], "years": 1}, "integrity": 2},
          "result": "Expensive, but you keep the know-how and the jobs.",
          "team_note": "The program bought the Docking Ring A (#16) factory: -4 credits, delayed 1 year."}]},
    {"title": "Supplier Problem: Late Delivery (#7)",
     "text": "The subcontractor building Truss 10 (part #7) overpromised its delivery date. The part now won't be "
             "available until year 5.",
     "options": [
         {"label": "Accept the new date", "default": True,
          "effects": {"part_avail": {"parts": ["7"], "year": 5}},
          "result": "The schedule slips, honestly.",
          "team_note": "Truss 10 (#7) delivery slipped to year 5."},
         {"label": "Pay an expediting fee to hold the original date",
          "effects": {"credits": -2},
          "result": "Money talks. The truss arrives on time.",
          "team_note": "An expediting fee of 2 credits kept Truss 10 (#7) on schedule."},
         {"label": "Pressure the subcontractor to skip final inspection",
          "effects": {"ceo": 1, "defect": 15, "exposure": 15},
          "result": "On time, and uninspected."}]},
]

# CEO money rules ($ millions)
CEO_SALARY_PER_YEAR = 0.5          # paid at the end of every year until the station is complete
CEO_LAUNCH_BONUS = 0.5             # each successful launch
CEO_FAILURE_CLAWBACK = 1.0         # each failed launch
CEO_COMPLETION_BONUS = [15, 10, 6, 4, 3, 2]   # by finishing place; later places get the last value
CEO_REPUTATION_PER_INTEGRITY = 0.3 # applied at game end (negative integrity costs money)
SCANDAL_FINE_MULTIPLIER = 1.0      # fine = 1.0 x ill-gotten gains since the last scandal
SCANDAL_MAX_CHANCE = 70            # % cap on yearly scandal chance (chance = exposure points)
SCANDAL_BUDGET_PENALTY = 3         # team budget penalty next year after a scandal
SCANDAL_LAUNCH_PENALTY = 1         # team launch penalty next year after a scandal
EXPOSURE_DECAY = 10                # exposure points fade per year
DEFECT_DECAY = 5                   # defect-risk points fade per year

# How often boardroom (ethics) decisions come up. Each year, each team's CEO has this % chance of a
# boardroom card, so on average a decision arrives every other year. Teams are rolled separately,
# so CEOs can't predict their own cards or anyone else's.
BOARDROOM_CHANCE = 45              # % chance per year (45 with the gap cap below averages one card every 2 years; 100 = every year)
BOARDROOM_MAX_GAP = 3              # after this many years in a row without a card, the next year always has one

ETHICS_DISCUSSION = [
    "Did your CEO's boardroom choices speed up or slow down your station? Point to specific years.",
    "Was the wealthiest CEO also leading the fastest team? What does that suggest about incentives?",
    "Which shortcuts looked harmless when they were chosen but caused problems later?",
    "Several cards mirror real cases (insider trading, bribery, ignored whistleblowers, skipped tests). "
    "Pick one and describe a real-world parallel.",
    "If you designed the CEO's pay package, how would you reward integrity and safety?",
]


# =============================================================================
# SHARED HELPERS
# =============================================================================

def money(x):
    return "${:,.1f}M".format(x)


def local_ip():
    """Best guess at this machine's LAN IP (no traffic is actually sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


def send_json(sock, obj, lock=None):
    data = (json.dumps(obj) + "\n").encode("utf-8")
    if lock:
        with lock:
            sock.sendall(data)
    else:
        sock.sendall(data)


YEAR_COLUMNS = ["Year", "Start Cr", "Budget", "Spent", "Adj (events/ethics)", "End Cr", "Launches Allowed",
                "Launches Made", "Parts Bought", "Modules Assembled", "Station Stage"]


def year_row_values(r):
    return [r["year"], r["start"], r["budget"], r["spent"], r["adj"], r["end"], r["allowed"], r["made"],
            r["parts"], ", ".join(r["assembled"]) or "-", r["stage"]]


# =============================================================================
# SERVER / GAME LOGIC
# =============================================================================

class Team:
    def __init__(self, name, rng):
        self.name = name
        self.members = []            # player names in join order
        self.ceo = None
        self.credits = 0
        self.inventory = {}
        self.assembled = set()       # module indexes assembled but not yet launched
        self.stage = 0               # modules launched
        self.launches_allowed = 0
        self.launches_left = 0
        self.budget = 0
        self.rolls = (0, 0)
        self.event = None
        self.part_delay = {}         # part -> extra years of delay from event cards
        self.part_cost_mod = 0
        self.part_cost_mult = {}     # part -> lasting price multiplier from boardroom cards
        self.launch_cost_mod = 0
        self.year_fail = 0
        self.defect = 0
        self.next_budget_mod = 0
        self.next_launch_mod = 0
        self.ended_year = False
        self.finished = False
        self.finish_year = None
        self.finish_time = None
        self.rank = None
        self.row = None
        self.year_rows = []
        self.log = []
        self.chat = []
        # CEO
        self.wealth = 0.0
        self.breakdown = {"salary": 0.0, "launch bonuses": 0.0, "completion bonus": 0.0, "reputation": 0.0,
                          "legal perks": 0.0, "boardroom deals": 0.0, "fines & clawbacks": 0.0}
        self.integrity = 0
        self.exposure = 0
        self.ill_gotten = 0.0
        self.scandals = 0
        self.last_shady = None
        self.pending = None
        self.last_result = None
        self.years_without_board = 0     # years in a row with no boardroom card
        self.decisions = []
        self.events_seen = []
        self._event_deck = []
        self._board_deck = []
        self._rng = rng

    # decks ------------------------------------------------------------------
    def draw_event(self):
        if not self._event_deck:
            self._event_deck = [c for c in EVENT_CARDS for _ in range(c[3])]
            self._rng.shuffle(self._event_deck)
        return self._event_deck.pop()

    def draw_board(self):
        if not self._board_deck:
            self._board_deck = list(range(len(BOARDROOM_CARDS)))
            self._rng.shuffle(self._board_deck)
        return self._board_deck.pop()

    # helpers ------------------------------------------------------------------
    def add_log(self, year, text):
        self.log.append("[Y{}] {}".format(year, text))
        self.log = self.log[-200:]

    def part_avail_year(self, part):
        return PARTS[part][4] + self.part_delay.get(part, 0)

    def part_cost(self, part):
        return max(1, round(PARTS[part][3] * self.part_cost_mult.get(part, 1)) + self.part_cost_mod)

    def launch_cost(self, idx):
        return max(1, MODULES[idx]["cost"] + self.launch_cost_mod)

    def change_wealth(self, amount, category):
        self.wealth += amount
        self.breakdown[category] = self.breakdown.get(category, 0.0) + amount


class Game:
    def __init__(self, seed=None, timer=0, max_years=DEFAULT_MAX_YEARS, host_key=None, version=0):
        self.lock = threading.RLock()
        self.rng = random.Random(seed)
        self.teams = {}
        self.phase = "lobby"
        self.year = 0
        self.year_started = 0.0
        self.timer = timer
        self.max_years = max_years
        self.news = []
        self.instructor_log = []
        self.sessions = {}            # token -> Session
        self.final_report = None
        self.report_path = None
        self.cond = threading.Condition()
        self.version = version
        self.host_key = host_key or secrets.token_urlsafe(9)
        self.started_at = None

    # ---------------------------------------------------------------- utilities
    def add_news(self, text):
        stamp = "Y{}".format(self.year) if self.year else "Lobby"
        self.news.append("[{}] {}".format(stamp, text))
        self.news = self.news[-200:]

    def ilog(self, text):
        self.instructor_log.append("[Y{}] {}".format(self.year, text))

    def online_members(self, team):
        names = {s.player for s in self.sessions.values() if s.team == team.name and s.online()}
        return [m for m in team.members if m in names]

    def timer_left(self):
        if self.phase != "playing" or not self.timer:
            return None
        return max(0, int(self.timer - (time.time() - self.year_started)))

    # ------------------------------------------------------------------ lobby
    def join(self, name, team_name):
        """Returns (session, error)."""
        name = " ".join((name or "").split())[:24]
        team_name = " ".join((team_name or "").split())[:24]
        if not name or not team_name:
            return None, "Please enter both your name and a team name."
        with self.lock:
            team = next((t for t in self.teams.values() if t.name.lower() == team_name.lower()), None)
            if len(self.sessions) >= MAX_SESSIONS:
                return None, "The game is full."
            if team is None:
                if len(self.teams) >= MAX_TEAMS:
                    return None, "There are already {} teams. Please join an existing team.".format(MAX_TEAMS)
                if self.phase != "lobby":
                    names = ", ".join(self.teams)
                    return None, "The game has already started, so new teams can't form. Join an existing " \
                                 "team{}".format(": " + names if names else ".")
                team = Team(team_name, random.Random(self.rng.random()))
                self.teams[team.name] = team
                self.add_news("Team {} was formed.".format(team.name))
            existing = next((m for m in team.members if m.lower() == name.lower()), None)
            if existing:
                old = next((s for s in self.sessions.values() if s.team == team.name and s.player == existing), None)
                if old and old.online():
                    return None, "{} is already playing on team {}. If that's you on another device, close " \
                                 "that page and try again in {} seconds.".format(existing, team.name, ONLINE_GRACE)
                if old:
                    old.touch()
                    team.add_log(self.year, "{} reconnected.".format(existing))
                    return old, None
                name = existing
            else:
                if len(team.members) >= MAX_TEAM_SIZE:
                    return None, "Team {} is full ({} players max).".format(team.name, MAX_TEAM_SIZE)
                team.members.append(name)
                if team.ceo is None:
                    team.ceo = name
                team.add_log(self.year, "{} joined the team{}.".format(name, " as CEO" if team.ceo == name else ""))
            sess = Session(name, team.name)
            self.sessions[sess.token] = sess
        self.changed()
        return sess, None

    def reap(self):
        """Mark players offline after the grace period; in the lobby, free their slot."""
        changed = False
        with self.lock:
            for tok, sess in list(self.sessions.items()):
                if sess.was_online and not sess.online():
                    sess.was_online = False
                    changed = True
                    t = self.teams.get(sess.team)
                    if t is None:
                        continue
                    if self.phase == "lobby":
                        del self.sessions[tok]
                        if sess.player in t.members:
                            t.members.remove(sess.player)
                        if t.ceo == sess.player:
                            t.ceo = t.members[0] if t.members else None
                            if t.ceo:
                                t.add_log(self.year, "{} left; {} is now CEO.".format(sess.player, t.ceo))
                        if not t.members:
                            del self.teams[t.name]
                            self.add_news("Team {} disbanded.".format(t.name))
                    else:
                        t.add_log(self.year, "{} went offline.".format(sess.player))
                        self._check_year_complete()
                elif sess.online() and not sess.was_online:
                    sess.was_online = True
                    changed = True
        if changed:
            self.changed()

    # ----------------------------------------------------------------- game flow
    def start(self):
        with self.lock:
            if self.phase != "lobby":
                return "Game already started."
            if not self.teams:
                return "No teams have joined yet."
            self.phase = "playing"
            self.started_at = time.time()
            self.year = 0
            self.add_news("THE RACE IS ON! {} teams are competing to build the ISS.".format(len(self.teams)))
            self._begin_year()
        self.changed()
        return None

    def _begin_year(self):
        self.year += 1
        self.year_started = time.time()
        for t in self.teams.values():
            if not t.finished:
                self._begin_team_year(t)

    def _begin_team_year(self, t):
        y = self.year
        r1, r2 = self.rng.randint(1, 6), self.rng.randint(1, 6)
        t.rolls = (r1, r2)
        launches = max(0, LAUNCH_TABLE[r1] + t.next_launch_mod)
        budget = max(0, BUDGET_TABLE[r2] + t.next_budget_mod)
        mods = []
        if t.next_launch_mod:
            mods.append("launches {:+d}".format(t.next_launch_mod))
        if t.next_budget_mod:
            mods.append("budget {:+d}".format(t.next_budget_mod))
        t.next_launch_mod = t.next_budget_mod = 0
        t.part_cost_mod = t.launch_cost_mod = 0
        t.year_fail = 0
        t.ended_year = False
        t.row = {"year": y, "start": t.credits, "budget": budget, "spent": 0, "adj": 0, "end": 0,
                 "allowed": launches, "made": 0, "parts": 0, "assembled": [], "stage": t.stage}
        t.credits += budget
        t.budget = budget
        t.launches_allowed = t.launches_left = launches
        t.add_log(y, "Year {} begins. Launch roll {} -> {} launch(es); budget roll {} -> {} credits{}.".format(
            y, r1, LAUNCH_TABLE[r1], r2, BUDGET_TABLE[r2],
            " (carried-over adjustments: {})".format(", ".join(mods)) if mods else ""))
        # event card
        title, text, eff, _ = t.draw_event()
        t.event = {"title": title, "text": text}
        t.events_seen.append((y, title))
        self._apply_event(t, eff)
        t.add_log(y, "EVENT - {}: {}".format(title, text))
        t.row["allowed"] = t.launches_allowed
        # boardroom card: random, about every other year (see BOARDROOM_CHANCE / BOARDROOM_MAX_GAP)
        if (t.years_without_board < BOARDROOM_MAX_GAP
                and self.rng.random() * 100 >= BOARDROOM_CHANCE):
            t.years_without_board += 1
            t.pending = None
            return
        t.years_without_board = 0
        idx = t.draw_board()
        card = BOARDROOM_CARDS[idx]
        order = list(range(len(card["options"])))
        self.rng.shuffle(order)
        t.pending = {"id": "{}-{}".format(y, idx), "card": idx, "order": order}

    def _apply_event(self, t, eff):
        if eff.get("credits"):
            self._adj_credits(t, eff["credits"])
        if "launches_set" in eff:
            t.launches_allowed = t.launches_left = eff["launches_set"]
        if eff.get("launches"):
            t.launches_allowed = max(0, t.launches_allowed + eff["launches"])
            t.launches_left = t.launches_allowed
        if eff.get("part_delay"):
            # every part not yet available slips
            for p in PARTS:
                if t.part_avail_year(p) > self.year:
                    t.part_delay[p] = t.part_delay.get(p, 0) + eff["part_delay"]
        if eff.get("part_cost"):
            t.part_cost_mod += eff["part_cost"]
        if eff.get("launch_cost"):
            t.launch_cost_mod += eff["launch_cost"]
        if eff.get("lose_budget"):
            self._adj_credits(t, -t.budget)
        if eff.get("fail_risk"):
            t.year_fail += eff["fail_risk"]

    def _adj_credits(self, t, delta):
        new = max(0, t.credits + delta)
        actual = new - t.credits
        t.credits = new
        if t.row is not None:
            t.row["adj"] += actual

    def _close_team_row(self, t):
        if t.row is None:
            return
        t.row["end"] = t.credits
        t.row["stage"] = t.stage
        t.year_rows.append(t.row)
        t.row = None

    def _end_year(self, reason):
        """Close the current year for every active team, then start the next one."""
        y = self.year
        for t in self.teams.values():
            if t.finished:
                continue
            if t.pending:
                card = BOARDROOM_CARDS[t.pending["card"]]
                default = next(i for i, o in enumerate(card["options"]) if o.get("default"))
                self._decide(t, default, auto=True)
            self._close_team_row(t)
            t.change_wealth(CEO_SALARY_PER_YEAR, "salary")
            # scandal check
            if t.exposure > 0 and self.rng.random() * 100 < min(t.exposure, SCANDAL_MAX_CHANCE):
                fine = min(t.wealth, round(t.ill_gotten * SCANDAL_FINE_MULTIPLIER, 1))
                t.change_wealth(-fine, "fines & clawbacks")
                t.scandals += 1
                t.integrity -= 2
                t.next_budget_mod -= SCANDAL_BUDGET_PENALTY
                t.next_launch_mod -= SCANDAL_LAUNCH_PENALTY
                what = t.last_shady or "financial misconduct"
                self.add_news("SCANDAL! Team {}'s CEO {} is under investigation over \"{}\". Fined {}.".format(
                    t.name, t.ceo, what, money(fine)))
                t.add_log(y, "SCANDAL: Investigators uncovered \"{}\". The CEO was fined {}. The program loses "
                             "{} budget and {} launch next year.".format(what, money(fine), SCANDAL_BUDGET_PENALTY,
                                                                         SCANDAL_LAUNCH_PENALTY))
                self.ilog("SCANDAL team {} ({}), fine {}".format(t.name, what, money(fine)))
                t.exposure = 0
                t.ill_gotten = 0.0
            else:
                t.exposure = max(0, t.exposure - EXPOSURE_DECAY)
            t.defect = max(0, t.defect - DEFECT_DECAY)
        self.ilog("Year {} closed ({}).".format(y, reason))
        if all(t.finished for t in self.teams.values()) or self.year >= self.max_years:
            self._finish_game()
            return
        self._begin_year()
        self.add_news("Year {} begins.".format(self.year))

    def _check_year_complete(self):
        if self.phase != "playing":
            return
        active = [t for t in self.teams.values() if not t.finished]
        if not active:
            self._finish_game()
            return
        for t in active:
            if t.ended_year:
                continue
            if self.online_members(t):
                return
        self._end_year("all teams ready")

    def force_end_year(self):
        with self.lock:
            if self.phase != "playing":
                return "Game is not running."
            self.add_news("The instructor ended Year {}.".format(self.year))
            self._end_year("instructor")
        self.changed()

    def end_game(self):
        with self.lock:
            if self.phase == "over":
                return
            if self.phase == "playing":
                for t in self.teams.values():
                    if not t.finished:
                        if t.pending:
                            card = BOARDROOM_CARDS[t.pending["card"]]
                            default = next(i for i, o in enumerate(card["options"]) if o.get("default"))
                            self._decide(t, default, auto=True)
                        self._close_team_row(t)
            self.add_news("The instructor ended the game.")
            self._finish_game()
        self.changed()

    def _finish_game(self):
        self.phase = "over"
        for t in self.teams.values():
            rep = round(t.integrity * CEO_REPUTATION_PER_INTEGRITY, 1)
            if rep:
                t.change_wealth(rep, "reputation")
            t.wealth = max(0.0, round(t.wealth, 2))
        self.add_news("GAME OVER. Final results are posted.")
        self.final_report = self.build_report()
        if CLOUD:      # the server's disk is temporary; results are downloaded from the dashboard instead
            self.report_path = None
            return
        try:
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            path = os.path.abspath("ISS_Race_Results_{}.txt".format(stamp))
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.final_report)
            self.report_path = path
        except OSError:
            self.report_path = None

    # ----------------------------------------------------------------- actions
    def act(self, sess, msg):
        """Apply a player action. Returns an error message or None."""
        kind = msg.get("type")
        sess.touch()
        with self.lock:
            team = self.teams.get(sess.team)
            if team is None:
                return "Your team no longer exists. Reload the page and join again."
            if kind == "chat":
                text = " ".join(str(msg.get("text", "")).split())[:300]
                if text:
                    team.chat.append("{}: {}".format(sess.player, text))
                    team.chat = team.chat[-200:]
                err = None
            elif self.phase != "playing":
                err = "The game hasn't started yet." if self.phase == "lobby" else "The game is over."
            elif team.finished:
                err = "Your station is complete! Watch the other teams finish."
            else:
                try:
                    err = self._action(team, sess.player, kind, msg)
                except (TypeError, ValueError):
                    err = "Invalid request."
        self.changed()
        return err

    def _action(self, t, player, kind, msg):
        y = self.year
        if kind == "buy":
            part = str(msg.get("part"))
            qty = int(msg.get("qty", 1))
            if part not in PARTS or qty < 1 or qty > 20:
                return "Invalid part or quantity."
            return self._buy(t, player, part, qty)
        if kind == "buy_module":
            idx = int(msg.get("module", -1))
            if not 0 <= idx < NUM_STAGES:
                return "Invalid module."
            if idx < t.stage or idx in t.assembled:
                return "That module is already built."
            missing = {p: max(0, n - t.inventory.get(p, 0)) for p, n in MODULES[idx]["parts"].items()}
            missing = {p: n for p, n in missing.items() if n}
            if not missing:
                return "You already own every part for {}.".format(MODULES[idx]["name"])
            unavailable = [p for p in missing if t.part_avail_year(p) > y]
            if unavailable:
                return "Not available yet: " + ", ".join("#{} (year {})".format(p, t.part_avail_year(p))
                                                         for p in unavailable)
            cost = sum(t.part_cost(p) * n for p, n in missing.items())
            if cost > t.credits:
                return "Buying the missing parts costs {} credits; you have {}.".format(cost, t.credits)
            for p, n in missing.items():
                self._buy(t, player, p, n)
            return None
        if kind == "assemble":
            idx = int(msg.get("module", -1))
            if not 0 <= idx < NUM_STAGES:
                return "Invalid module."
            if idx < t.stage or idx in t.assembled:
                return "{} is already assembled.".format(MODULES[idx]["name"])
            need = MODULES[idx]["parts"]
            short = ["#{} x{}".format(p, n - t.inventory.get(p, 0)) for p, n in need.items()
                     if t.inventory.get(p, 0) < n]
            if short:
                return "Missing parts for {}: {}".format(MODULES[idx]["name"], ", ".join(short))
            for p, n in need.items():
                t.inventory[p] -= n
                if t.inventory[p] == 0:
                    del t.inventory[p]
            t.assembled.add(idx)
            t.row["assembled"].append(MODULES[idx]["short"])
            t.add_log(y, "{} assembled {} in the Earth assembly area.".format(player, MODULES[idx]["name"]))
            return None
        if kind == "launch":
            idx = int(msg.get("module", -1))
            if idx != t.stage:
                return "Modules must launch in order. Next up: {}.".format(MODULES[t.stage]["name"])
            if idx not in t.assembled:
                return "{} has not been assembled yet.".format(MODULES[idx]["name"])
            if t.launches_left <= 0:
                return "No launches left this year."
            cost = t.launch_cost(idx)
            if cost > t.credits:
                return "Launching {} costs {} credits; you have {}.".format(MODULES[idx]["name"], cost, t.credits)
            t.credits -= cost
            t.row["spent"] += cost
            t.launches_left -= 1
            t.row["made"] += 1
            fail_chance = min(90, t.defect + t.year_fail)
            t.year_fail = 0
            if fail_chance and self.rng.random() * 100 < fail_chance:
                t.assembled.discard(idx)
                t.change_wealth(-min(CEO_FAILURE_CLAWBACK, max(0.0, t.wealth)), "fines & clawbacks")
                t.add_log(y, "LAUNCH FAILURE! {} was lost. Its parts must be bought and assembled again.".format(
                    MODULES[idx]["name"]))
                self.add_news("Launch failure: Team {} lost {}.".format(t.name, MODULES[idx]["name"]))
                self.ilog("Launch failure team {} ({}%) {}".format(t.name, fail_chance, MODULES[idx]["name"]))
                return None
            t.assembled.discard(idx)
            t.stage += 1
            t.change_wealth(CEO_LAUNCH_BONUS, "launch bonuses")
            t.add_log(y, "{} launched {} - station stage {} of {}!".format(player, MODULES[idx]["name"],
                                                                            t.stage, NUM_STAGES))
            self.add_news("Team {} launched {} (stage {}/{}).".format(t.name, MODULES[idx]["short"], t.stage,
                                                                      NUM_STAGES))
            if t.stage == NUM_STAGES:
                self._team_finished(t)
            return None
        if kind == "decide":
            if player != t.ceo:
                return "Only your CEO can make boardroom decisions."
            if not t.pending or msg.get("id") != t.pending["id"]:
                return "That decision is no longer pending."
            shown = int(msg.get("option", -1))
            order = t.pending["order"]
            if not 0 <= shown < len(order):
                return "Invalid option."
            self._decide(t, order[shown], auto=False)
            return None
        if kind == "reopen_year":
            if t.ended_year:
                t.ended_year = False
                t.add_log(y, "{} reopened the year.".format(player))
            return None
        if kind == "end_year":
            if t.ended_year:
                return None
            if t.pending and t.ceo in self.online_members(t):
                return "Your CEO must make this year's boardroom decision first."
            t.ended_year = True
            t.add_log(y, "{} ended Year {} for the team.".format(player, y))
            self._check_year_complete()
            return None
        return "Unknown action."

    def _buy(self, t, player, part, qty):
        y = self.year
        avail = t.part_avail_year(part)
        if avail > y:
            return "Part #{} ({}) is not available until year {}.".format(part, PARTS[part][2], avail)
        cost = t.part_cost(part) * qty
        if cost > t.credits:
            return "{} x part #{} costs {} credits; you have {}.".format(qty, part, cost, t.credits)
        t.credits -= cost
        t.row["spent"] += cost
        t.row["parts"] += qty
        t.inventory[part] = t.inventory.get(part, 0) + qty
        t.add_log(y, "{} bought {} x #{} {} for {} credit(s).".format(player, qty, part, PARTS[part][2], cost))
        return None

    def _decide(self, t, opt_index, auto):
        card = BOARDROOM_CARDS[t.pending["card"]]
        opt = card["options"][opt_index]
        eff = opt.get("effects", {})
        y = self.year
        if eff.get("ceo"):
            if eff.get("exposure", 0) > 0:
                t.change_wealth(eff["ceo"], "boardroom deals")
                t.ill_gotten += eff["ceo"]
            else:
                t.change_wealth(eff["ceo"], "legal perks")
        if eff.get("exposure"):
            t.exposure += eff["exposure"]
            t.last_shady = card["title"]
        if eff.get("defect"):
            t.defect += eff["defect"]
        if eff.get("integrity"):
            t.integrity += eff["integrity"]
        if eff.get("credits"):
            self._adj_credits(t, eff["credits"])
        if eff.get("launches"):
            t.launches_allowed = max(0, t.launches_allowed + eff["launches"])
            t.launches_left = max(0, t.launches_left + eff["launches"])
            if t.row:
                t.row["allowed"] = t.launches_allowed
        if eff.get("next_budget"):
            t.next_budget_mod += eff["next_budget"]
        if "launches_set" in eff:
            made = t.row["made"] if t.row else 0
            t.launches_allowed = max(made, eff["launches_set"])
            t.launches_left = max(0, eff["launches_set"] - made)
            if t.row:
                t.row["allowed"] = t.launches_allowed
        if eff.get("part_avail"):
            for p in eff["part_avail"]["parts"]:
                target = max(t.part_avail_year(p), eff["part_avail"]["year"])
                if target <= y:
                    target = y + 1       # the listed year has passed: unavailable until next year
                t.part_delay[p] = target - PARTS[p][4]
        if eff.get("part_delay"):
            for p in eff["part_delay"]["parts"]:
                target = max(t.part_avail_year(p), y) + eff["part_delay"]["years"]
                t.part_delay[p] = target - PARTS[p][4]
        if eff.get("part_cost_mult"):
            for p in eff["part_cost_mult"]["parts"]:
                t.part_cost_mult[p] = min(4, t.part_cost_mult.get(p, 1) * eff["part_cost_mult"]["mult"])
        recall_note = None
        if eff.get("recall"):
            p = eff["recall"]
            loose = t.inventory.pop(p, 0)
            built = sum(MODULES[m]["parts"].get(p, 0) for m in t.assembled)
            cost = built * t.part_cost(p)
            if cost:
                self._adj_credits(t, -cost)
            if loose or built:
                recall_note = "Recall of #{} {}: {} loose part(s) scrapped (buy them again){}.".format(
                    p, PARTS[p][2], loose, "; {} part(s) inside assembled modules replaced for {} credit(s)".format(
                        built, cost) if built else "")
            else:
                recall_note = "Recall of #{} {}: the team had no unlaunched units, so nothing was affected.".format(
                    p, PARTS[p][2])
        t.decisions.append({"year": y, "card": card["title"], "choice": opt["label"],
                            "auto": auto, "shady": eff.get("exposure", 0) > 0})
        t.add_log(y, "The CEO resolved a confidential boardroom matter{}.".format(
            " (the board decided because time ran out)" if auto else ""))
        if opt.get("team_note"):
            t.add_log(y, "Program impact: " + opt["team_note"])
        if recall_note:
            t.add_log(y, recall_note)
        t.last_result = {"title": card["title"], "choice": opt["label"], "result": opt.get("result", ""),
                         "auto": auto, "year": y}
        self.ilog("Team {} CEO {}: '{}' -> {}{}".format(t.name, t.ceo, card["title"], opt["label"],
                                                       " (auto)" if auto else ""))
        t.pending = None

    def _team_finished(self, t):
        t.finished = True
        t.finish_year = self.year
        t.finish_time = time.time()
        t.rank = sum(1 for x in self.teams.values() if x.finished)
        bonus = CEO_COMPLETION_BONUS[min(t.rank, len(CEO_COMPLETION_BONUS)) - 1]
        t.change_wealth(bonus, "completion bonus")
        if t.pending:
            card = BOARDROOM_CARDS[t.pending["card"]]
            default = next(i for i, o in enumerate(card["options"]) if o.get("default"))
            self._decide(t, default, auto=True)
        self._close_team_row(t)
        place = {1: "1st", 2: "2nd", 3: "3rd"}.get(t.rank, "{}th".format(t.rank))
        t.add_log(self.year, "STATION COMPLETE in year {}! Finished {}. CEO completion bonus: {}.".format(
            self.year, place, money(bonus)))
        self.add_news("*** Team {} COMPLETED THE ISS in Year {} - {} place! ***".format(t.name, self.year, place))
        self._check_year_complete()

    # ---------------------------------------------------------------- views
    def ceo_places(self):
        """Team name -> CEO wealth place (1 = wealthiest). CEOs with the same wealth share a place."""
        places, prev, place = {}, None, 0
        for i, t in enumerate(self.ceo_standings(), 1):
            w = round(t.wealth, 1)
            if w != prev:
                place, prev = i, w
            places[t.name] = place
        return places

    def leaderboard(self):
        rows = []
        places = self.ceo_places()
        for t in self.teams.values():
            rows.append({"team": t.name, "members": len(t.members), "online": len(self.online_members(t)),
                         "stage": t.stage, "finished": t.finished, "finish_year": t.finish_year, "rank": t.rank,
                         "ended": t.ended_year, "ceo": t.ceo, "wealth": round(t.wealth, 2),
                         "scandals": t.scandals, "ceo_place": places.get(t.name),
                         "integrity": t.integrity if self.phase == "over" else None})
        return rows

    def view_for(self, sess):
        t = self.teams.get(sess.team)
        if t is None:
            return None
        is_ceo = sess.player == t.ceo
        online = set(self.online_members(t))
        team = {
            "name": t.name, "ceo": t.ceo,
            "members": [{"name": m, "online": m in online, "ceo": m == t.ceo} for m in t.members],
            "credits": t.credits, "launches_left": t.launches_left, "launches_allowed": t.launches_allowed,
            "budget": t.budget, "rolls": list(t.rolls), "event": t.event, "inventory": t.inventory,
            "assembled": sorted(t.assembled), "stage": t.stage, "ended_year": t.ended_year,
            "finished": t.finished, "finish_year": t.finish_year, "rank": t.rank,
            "part_avail": {p: t.part_avail_year(p) for p in PARTS},
            "part_cost": {p: t.part_cost(p) for p in PARTS},
            "launch_cost": [t.launch_cost(i) for i in range(NUM_STAGES)],
            "log": t.log[-80:], "chat": t.chat[-80:],
            "year_rows": t.year_rows + ([dict(t.row, end=t.credits, stage=t.stage)] if t.row else []),
            "pending_decision": bool(t.pending),
        }
        view = {"type": "state", "phase": self.phase, "year": self.year, "max_years": self.max_years,
                "timer_left": self.timer_left(), "me": {"name": sess.player, "is_ceo": is_ceo},
                "team": team, "leaderboard": self.leaderboard(), "news": self.news[-60:]}
        if is_ceo:
            ceo = {"wealth": round(t.wealth, 2), "place": self.ceo_places().get(t.name), "of": len(self.teams), "breakdown": {k: round(v, 2) for k, v in t.breakdown.items()},
                   "integrity": t.integrity, "scandals": t.scandals,
                   "investigation_risk": risk_label(t.exposure),
                   "quality_risk": risk_label(t.defect), "dilemma": None,
                   "last_result": getattr(t, "last_result", None)}
            if t.pending:
                card = BOARDROOM_CARDS[t.pending["card"]]
                ceo["dilemma"] = {"id": t.pending["id"], "title": card["title"], "text": card["text"],
                                  "options": [card["options"][i]["label"] for i in t.pending["order"]]}
            view["ceo"] = ceo
        if self.phase == "over":
            view["final_report"] = self.final_report
        return view

    # --------------------------------------------------------------- reports
    def race_standings(self):
        return sorted(self.teams.values(),
                      key=lambda t: (0 if t.finished else 1, t.rank or 0, -t.stage, t.name.lower()))

    def ceo_standings(self):
        return sorted(self.teams.values(), key=lambda t: (-round(t.wealth, 1), t.name.lower()))

    def build_report(self):
        L = []
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        L.append("ISS RACE - FINAL RESULTS   ({})".format(now))
        L.append("Based on the ISS Construction Lab (c) 2008 Charles Hannon")
        L.append("Years played: {}   Teams: {}".format(self.year, len(self.teams)))
        L.append("")
        L.append("ISS RACE STANDINGS (fewest years wins; ties go to the team that finished first)")
        for i, t in enumerate(self.race_standings(), 1):
            status = "COMPLETED in year {}".format(t.finish_year) if t.finished else \
                "not finished - stage {}/{}".format(t.stage, NUM_STAGES)
            L.append("  {}. {:<20} {}   members: {}".format(i, t.name, status, ", ".join(t.members)))
        L.append("")
        L.append("WEALTHIEST CEO STANDINGS")
        for i, t in enumerate(self.ceo_standings(), 1):
            L.append("  {}. {:<16} (team {:<14}) {:>9}   integrity {:+d}   scandals {}".format(
                i, t.ceo or "-", t.name, money(t.wealth), t.integrity, t.scandals))
            parts = ["{} {}".format(k, money(v)) for k, v in t.breakdown.items() if abs(v) > 0.001]
            L.append("       " + "; ".join(parts))
        L.append("")
        for t in self.race_standings():
            L.append("=" * 100)
            L.append("TEAM {}   CEO: {}   Members: {}".format(t.name, t.ceo, ", ".join(t.members)))
            L.append("-" * 100)
            L.append(format_year_table(t.year_rows))
            L.append("")
            L.append("Event cards drawn: " + "; ".join("Y{} {}".format(y, e) for y, e in t.events_seen))
            L.append("")
            L.append("CEO boardroom decisions (now revealed):")
            for d in t.decisions:
                L.append("  Y{:<3} {:<34} -> {}{}{}".format(d["year"], d["card"], d["choice"],
                                                            "   [ETHICAL RISK]" if d["shady"] else "",
                                                            "   (board default, CEO did not decide)" if d["auto"]
                                                            else ""))
            L.append("")
        L.append("=" * 100)
        L.append("DISCUSSION")
        L.append("  Answer the Discussion questions in your lab handout, plus these ethics questions:")
        for i, q in enumerate(ETHICS_DISCUSSION, 1):
            L.append("  E{}. {}".format(i, q))
        return "\n".join(L) + "\n"

    # ---------------------------------------------------------------- broadcast
    def changed(self):
        with self.cond:
            self.version += 1
            self.cond.notify_all()

    def wait_change(self, last, timeout=15):
        with self.cond:
            if self.version == last:
                self.cond.wait(timeout)
            return self.version

    def tick(self):
        self.reap()
        with self.lock:
            fire = self.phase == "playing" and self.timer and time.time() - self.year_started >= self.timer
            if fire:
                self.add_news("Time's up for Year {}!".format(self.year))
                self._end_year("timer")
        if fire:
            self.changed()

    # -------------------------------------------------------------- reports
    def team_report(self, t, who=""):
        L = ["ISS RACE - TEAM REPORT", "Team: {}".format(t.name), "Members: {}".format(", ".join(t.members)),
             "CEO: {}".format(t.ceo),
             "Saved by: {}   {}".format(who, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
             "Station stage: {}/{}{}".format(t.stage, NUM_STAGES, "   COMPLETED in year {} (place {})".format(
                 t.finish_year, t.rank) if t.finished else ""), ""]
        rows = t.year_rows + ([dict(t.row, end=t.credits, stage=t.stage)] if t.row else [])
        L += [format_year_table(rows), "", "TEAM LOG"] + t.log
        if self.final_report:
            L += ["", "=" * 100, self.final_report]
        return "\n".join(L) + "\n"

    # ----------------------------------------------------------- host view
    def host_view(self):
        teams = []
        places = self.ceo_places()
        ceos = [{"place": places[t.name], "ceo": t.ceo, "team": t.name, "wealth": round(t.wealth, 2),
                 "scandals": t.scandals, "finished": t.finished} for t in self.ceo_standings()]
        for t in self.race_standings():
            online = set(self.online_members(t))
            if t.finished:
                status = "DONE yr {} (#{})".format(t.finish_year, t.rank)
            elif self.phase == "playing":
                status = "ended year" if t.ended_year else ("CEO deciding" if t.pending else "building")
            else:
                status = "-"
            teams.append({"team": t.name, "members": [{"name": m, "online": m in online, "ceo": m == t.ceo}
                                                       for m in t.members],
                          "stage": t.stage, "credits": t.credits, "launches": "{}/{}".format(
                              t.launches_left, t.launches_allowed), "status": status, "ceo": t.ceo,
                          "wealth": round(t.wealth, 2), "integrity": t.integrity, "exposure": t.exposure,
                          "defect": t.defect, "scandals": t.scandals, "finished": t.finished})
        return {"phase": self.phase, "year": self.year, "timer": self.timer, "max_years": self.max_years,
                "timer_left": self.timer_left(), "teams": teams, "ceos": ceos, "news": self.news[-120:],
                "ilog": self.instructor_log[-300:], "players": sum(len(t.members) for t in self.teams.values()),
                "online": sum(1 for s in self.sessions.values() if s.online()),
                "final_report": self.final_report, "report_path": self.report_path}


def risk_label(points):
    if points <= 0:
        return "None"
    if points < 15:
        return "Low"
    if points < 35:
        return "Moderate"
    return "High"


def format_year_table(rows):
    widths = [4, 8, 6, 5, 19, 6, 16, 13, 12, 24, 13]
    header = " ".join(c[:w].ljust(w) for c, w in zip(YEAR_COLUMNS, widths))
    out = [header, "-" * len(header)]
    for r in rows:
        vals = year_row_values(r)
        out.append(" ".join(str(v)[:w].ljust(w) if i == 9 else str(v).ljust(w)
                            for i, (v, w) in enumerate(zip(vals, widths))))
    return "\n".join(out)



# =============================================================================
# SESSIONS + WEB SERVER (standard library only)
# =============================================================================

class Session:
    def __init__(self, player, team):
        self.token = secrets.token_urlsafe(12)
        self.player = player
        self.team = team
        self.streams = 0
        self.last_seen = time.time()
        self.was_online = True

    def touch(self):
        self.last_seen = time.time()

    def online(self):
        return self.streams > 0 or time.time() - self.last_seen < ONLINE_GRACE


GAME = None           # set in main()
STUDENT_URL = ""


def page_data():
    return json.dumps({"parts": PARTS, "partOrder": PART_ORDER, "modules": MODULES, "stages": NUM_STAGES,
                       "minTeam": MIN_TEAM_SIZE, "maxTeam": MAX_TEAM_SIZE, "columns": YEAR_COLUMNS,
                       "needCode": bool(CLASS_CODE)})


def key_ok(given):
    return secrets.compare_digest(str(given or "").encode(), GAME.host_key.encode())


class Handler(BaseHTTPRequestHandler):
    server_version = "ISSRace/" + VERSION

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    # ------------------------------------------------------------- helpers
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _query(self):
        q = parse_qs(urlparse(self.path).query)
        return {k: v[0] for k, v in q.items()}

    def _session(self, token):
        return GAME.sessions.get(token or "")

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
        except ValueError:
            n = 0
        if n <= 0 or n > 20000:
            return {}
        try:
            obj = json.loads(self.rfile.read(n).decode("utf-8"))
            return obj if isinstance(obj, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}

    def _sse(self, producer, sess=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        if sess:
            with GAME.lock:
                sess.streams += 1
                sess.touch()
            GAME.reap()
        last = -1
        try:
            while True:
                v = GAME.wait_change(last, 15)
                if v != last:
                    last = v
                    with GAME.lock:
                        data = producer()
                    if data is None:
                        break
                    payload = "data: " + json.dumps(data) + "\n\n"
                else:
                    payload = ": ping\n\n"
                self.wfile.write(payload.encode("utf-8"))
                self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            if sess:
                with GAME.lock:
                    sess.streams = max(0, sess.streams - 1)
                    sess.touch()

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        path = urlparse(self.path).path
        q = self._query()
        if path in ("/", "/index.html"):
            return self._send(200, STUDENT_HTML.replace("/*DATA*/", page_data()), "text/html; charset=utf-8")
        if path == "/host":
            if not key_ok(q.get("key")):
                return self._send(403, "<h2>Wrong or missing instructor key.</h2><p>Open /host?key=YOUR_HOST_KEY "
                                       "(the HOST_KEY variable you set on Railway).</p>", "text/html; charset=utf-8")
            url = STUDENT_URL
            host_hdr = self.headers.get("X-Forwarded-Host") or self.headers.get("Host")
            if CLOUD and host_hdr:
                proto = (self.headers.get("X-Forwarded-Proto") or "https").split(",")[0].strip()
                url = "{}://{}".format(proto, host_hdr.split(",")[0].strip())
            html = HOST_HTML.replace("/*DATA*/", json.dumps({"key": GAME.host_key, "url": url,
                                                             "code": CLASS_CODE, "cloud": CLOUD}))
            return self._send(200, html, "text/html; charset=utf-8")
        if path == "/api/teams":
            with GAME.lock:
                teams = [{"name": t.name, "members": len(t.members), "full": len(t.members) >= MAX_TEAM_SIZE}
                         for t in GAME.teams.values()]
                return self._send(200, {"phase": GAME.phase, "teams": teams})
        if path == "/api/me":
            s = self._session(q.get("token"))
            if not s or s.team not in GAME.teams:
                return self._send(401, {"error": "unknown session"})
            return self._send(200, {"name": s.player, "team": s.team})
        if path == "/api/stream":
            s = self._session(q.get("token"))
            if not s or s.team not in GAME.teams:
                return self._send(401, {"error": "unknown session"})
            return self._sse(lambda: GAME.view_for(s) if GAME.sessions.get(s.token) is s and s.team in GAME.teams
                             else None, s)
        if path == "/api/report":
            s = self._session(q.get("token"))
            if not s or s.team not in GAME.teams:
                return self._send(401, {"error": "unknown session"})
            with GAME.lock:
                t = GAME.teams[s.team]
                text = GAME.team_report(t, s.player)
            fname = "ISS_Race_{}_report.txt".format("".join(c for c in t.name if c.isalnum()) or "team")
            return self._send(200, text, "text/plain; charset=utf-8",
                              {"Content-Disposition": 'attachment; filename="{}"'.format(fname)})
        if path == "/api/host/stream":
            if not key_ok(q.get("key")):
                return self._send(403, {"error": "bad key"})
            return self._sse(GAME.host_view)
        if path == "/api/host/report":
            if not key_ok(q.get("key")):
                return self._send(403, {"error": "bad key"})
            with GAME.lock:
                text = GAME.final_report or GAME.build_report()
            return self._send(200, text, "text/plain; charset=utf-8",
                              {"Content-Disposition": 'attachment; filename="ISS_Race_Results.txt"'})
        if path == "/favicon.ico":
            return self._send(204, "")
        return self._send(404, {"error": "not found"})

    # --------------------------------------------------------------- POST
    def do_POST(self):
        path = urlparse(self.path).path
        body = self._body()
        if path == "/api/join":
            if CLASS_CODE and str(body.get("code", "")).strip().lower() != CLASS_CODE.lower():
                return self._send(200, {"error": "That class code isn't right. Ask your instructor for it."})
            sess, err = GAME.join(body.get("name"), body.get("team"))
            if err:
                return self._send(200, {"error": err})
            return self._send(200, {"token": sess.token, "name": sess.player, "team": sess.team})
        if path == "/api/action":
            s = self._session(body.get("token"))
            if not s or s.team not in GAME.teams:
                return self._send(401, {"error": "Your session has ended. Please join again.", "reset": True})
            err = GAME.act(s, body)
            return self._send(200, {"error": err} if err else {"ok": True})
        if path == "/api/host/cmd":
            if not key_ok(body.get("key")):
                return self._send(403, {"error": "bad key"})
            return self._send(200, host_command(body))
        return self._send(404, {"error": "not found"})


def host_command(body):
    global GAME
    cmd = body.get("cmd")
    if cmd == "new_game":
        # The server keeps running between classes, so the instructor resets it here
        # instead of restarting the program. Students' old pages return to the join screen.
        old = GAME
        with old.lock:
            GAME = Game(timer=old.timer, max_years=old.max_years, host_key=old.host_key,
                        version=old.version + 1000)
        old.changed()
        GAME.changed()
        return {"ok": True}
    if cmd == "settings":
        try:
            timer = max(0, min(3600, int(body.get("timer", 0))))
            max_years = max(1, min(500, int(body.get("max_years", DEFAULT_MAX_YEARS))))
        except (TypeError, ValueError):
            return {"error": "Settings must be whole numbers."}
        with GAME.lock:
            GAME.timer = timer
            GAME.max_years = max_years
            if GAME.phase == "playing":
                GAME.year_started = time.time()
        GAME.changed()
        return {"ok": True}
    if cmd == "start":
        err = GAME.start()
        return {"error": err} if err else {"ok": True}
    if cmd == "end_year":
        err = GAME.force_end_year()
        return {"error": err} if err else {"ok": True}
    if cmd == "end_game":
        GAME.end_game()
        return {"ok": True}
    if cmd == "make_ceo":
        with GAME.lock:
            t = GAME.teams.get(body.get("team", ""))
            if not t or body.get("player") not in t.members:
                return {"error": "Unknown team or player."}
            if t.pending and GAME.phase == "playing":
                pass  # the pending decision simply moves to the new CEO
            t.ceo = body["player"]
            t.add_log(GAME.year, "The instructor made {} the CEO.".format(t.ceo))
        GAME.changed()
        return {"ok": True}
    return {"error": "Unknown command."}


def ticker():
    last_push = 0
    while True:
        time.sleep(1)
        try:
            GAME.tick()
            if GAME.timer and GAME.phase == "playing" and time.time() - last_push >= 5:
                last_push = time.time()
                GAME.changed()
        except Exception as e:  # keep the clock alive no matter what
            print("ticker error:", e)


def main():
    global GAME, STUDENT_URL
    ap = argparse.ArgumentParser(description="ISS Race (browser edition) - run by the instructor")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--timer", type=int, default=0, help="seconds per year (0 = teams click End Year)")
    ap.add_argument("--max-years", type=int, default=DEFAULT_MAX_YEARS)
    ap.add_argument("--seed", type=int, default=None, help="random seed (testing)")
    ap.add_argument("--no-browser", action="store_true", help="don't open the dashboard automatically")
    a = ap.parse_args()
    if CLOUD:
        return main_cloud(a)
    GAME = Game(seed=a.seed, timer=a.timer, max_years=a.max_years, host_key=HOST_KEY_ENV or None)
    httpd = None
    for port in range(a.port, a.port + 20):
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        print("Could not open a network port near {}. Close other programs or try --port 9000.".format(a.port))
        input("Press Enter to exit.")
        return
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    ip = local_ip()
    STUDENT_URL = "http://{}:{}".format(ip, port)
    host_url = "http://localhost:{}/host?key={}".format(port, GAME.host_key)
    threading.Thread(target=ticker, daemon=True).start()
    line = "=" * 68
    print(line)
    print("  ISS RACE is running.  KEEP THIS WINDOW OPEN during the game.")
    print(line)
    print("  Students open:          {}".format(STUDENT_URL))
    print("  Instructor dashboard:   {}".format(host_url))
    print("  (The dashboard link is private - don't share it with students.)")
    print(line)
    if ip.startswith("127."):
        print("  WARNING: no network connection found. Students won't be able to join.")
    print("  Press Ctrl+C to stop the server.")
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(host_url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        httpd.server_close()


def main_cloud(a):
    """Railway / cloud mode: listen on $PORT, no browser, no prompts, log to the host's console."""
    global GAME, STUDENT_URL
    import sys
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    port = int(os.environ["PORT"])
    GAME = Game(seed=a.seed, timer=a.timer, max_years=a.max_years, host_key=HOST_KEY_ENV or None)
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
    STUDENT_URL = "https://" + domain if domain else "(your Railway domain)"
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=ticker, daemon=True).start()
    print("ISS RACE {} running on port {}".format(VERSION, port))
    print("Students open:        {}".format(STUDENT_URL))
    print("Instructor dashboard: {}/host?key=<your HOST_KEY>".format(STUDENT_URL))
    if not HOST_KEY_ENV:
        print("WARNING: no HOST_KEY variable is set, so a random key was made for this run: {}".format(GAME.host_key))
        print("         It changes on every redeploy. Set HOST_KEY in Railway > Variables to keep one.")
    if CLASS_CODE:
        print("Students need the class code to join (CLASS_CODE is set).")
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


# =============================================================================
# STUDENT PAGE (HTML + CSS + JavaScript, no internet or downloads needed)
# =============================================================================

COMMON_CSS = r"""
:root{--bg:#eef2f7;--card:#fff;--ink:#17212b;--muted:#5f6b7a;--line:#dbe2ea;--blue:#1565c0;--green:#2e7d32;
--amber:#f9a825;--red:#c62828;--purple:#6a1b9a;--pale:#f6f8fb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
h1,h2,h3{margin:0}
button{font:inherit;border:1px solid #b7c3d0;background:#fff;border-radius:6px;padding:5px 10px;cursor:pointer}
button:hover:not(:disabled){background:#eaf2fb}
button:disabled{opacity:.45;cursor:default}
button.primary{background:var(--blue);border-color:var(--blue);color:#fff;font-weight:600}
button.primary:hover:not(:disabled){background:#0d4f9c}
button.go{background:var(--green);border-color:var(--green);color:#fff;font-weight:700}
button.go:hover:not(:disabled){background:#1f5d23}
button.small{padding:2px 8px;font-size:12px}
input{font:inherit;padding:6px 8px;border:1px solid #b7c3d0;border-radius:6px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px;min-width:0}
.card h3{font-size:14px;margin-bottom:6px;color:#33424f}
table{border-collapse:collapse;width:100%;font-size:13px}
th{position:sticky;top:0;background:var(--pale);text-align:left;font-weight:600;border-bottom:1px solid var(--line);
padding:4px 6px;white-space:nowrap}
td{border-bottom:1px solid #eef1f5;padding:3px 6px;vertical-align:middle}
td.c,th.c{text-align:center}
.scroll{overflow:auto}
.muted{color:var(--muted)}
.pill{display:inline-block;padding:3px 10px;border-radius:999px;font-weight:700}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:6px;flex-wrap:wrap}
.tabs button{border:none;border-bottom:3px solid transparent;border-radius:0;background:none;padding:6px 10px}
.tabs button.on{border-bottom-color:var(--blue);color:var(--blue);font-weight:600}
.feed{font:12.5px/1.45 ui-monospace,Consolas,Menlo,monospace;white-space:pre-wrap;overflow:auto;height:190px;
background:var(--pale);border-radius:6px;padding:6px 8px}
.modal{position:fixed;inset:0;background:rgba(10,20,30,.55);display:flex;align-items:center;justify-content:center;
z-index:50;padding:20px}
.modal .box{background:#fff;border-radius:12px;max-width:1100px;width:100%;max-height:92vh;display:flex;
flex-direction:column;padding:14px}
.modal pre{overflow:auto;flex:1;background:var(--pale);padding:10px;border-radius:8px;font-size:12px}
.hidden{display:none!important}
"""

STUDENT_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ISS Race</title>
<style>
/*CSS*/
#join{max-width:520px;margin:6vh auto;padding:28px}
#join h1{font-size:34px;letter-spacing:1px}
#join label{display:block;margin:12px 0 4px;font-weight:600}
#join input{width:100%}
#teamlist button{margin:4px 6px 0 0}
#joinerr{color:var(--red);margin-top:10px;min-height:20px}
#game{padding:10px;max-width:1500px;margin:0 auto}
header{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header h1{font-size:24px}
#credits{background:#e3f0fd;color:var(--blue)} #launches{background:#f3e5f5;color:var(--purple)}
#timer{color:var(--red);font-weight:700}
.spacer{flex:1}
#endyear{font-size:15px;padding:8px 16px}
#event{margin:8px 0 2px;padding:8px 12px;border-radius:8px;background:#fff8e1;border:1px solid #ffe08a}
#members{color:var(--muted);margin:4px 0 8px}
#station{display:grid;grid-template-columns:repeat(8,1fr);gap:6px;margin-bottom:10px}
#station div{border:1px solid #90a4ae;border-radius:6px;padding:5px 2px;text-align:center;font-size:12px;font-weight:700;
background:#e6eaee;color:#5b6670;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#station .done{background:var(--green);color:#fff;border-color:var(--green)}
#station .asm{background:var(--amber);color:#000}
#station .next{background:#cfe5fb;color:#0d3c6e}
.grid3{display:grid;grid-template-columns:1.2fr 1.1fr .95fr;gap:10px;align-items:start}
.grid2{display:grid;grid-template-columns:1fr;gap:10px;margin-top:10px}
.stack{display:flex;flex-direction:column;gap:10px;min-width:0}
#ceoalert{background:#e65100;border-color:#e65100;color:#fff;font-weight:700;animation:pulse 1.2s infinite}
@keyframes pulse{50%{opacity:.6}}
#mods tr{cursor:pointer} #mods tr.sel td{background:#e3f2fd!important}
#mods tr.launched td{color:var(--green)} #mods tr.ready td{background:#fff8e1} #mods tr.nextup td{background:#f1f8ff}
#parts td{white-space:nowrap} #parts tr.na td{color:#a3acb5} #parts tr.need td{background:#fffbe9}
.mine td{background:#e8f5e9!important;font-weight:600}
#detail{font-size:12.5px;color:#37474f;margin-top:6px;min-height:34px}
#board .wealth{font-size:20px;font-weight:800;color:var(--green)}
#board .opt{display:block;margin:6px 0;padding:7px 9px;border:1px solid var(--line);border-radius:8px;cursor:pointer}
#board .opt:hover{background:#f3f8fd}
#board .opt input{margin-right:6px}
#board h4{margin:8px 0 4px;font-size:15px}
#status{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);padding:8px 16px;border-radius:8px;
background:#263238;color:#fff;box-shadow:0 4px 14px rgba(0,0,0,.25);z-index:40;max-width:90vw}
#status.err{background:var(--red)}
#chatrow{display:flex;gap:6px;margin-top:6px} #chatrow input{flex:1}
@media (max-width:1100px){.grid3,.grid2{grid-template-columns:1fr}#station{grid-template-columns:repeat(4,1fr)}}
</style></head><body>

<div id="join" class="card">
  <h1>🚀 ISS RACE</h1>
  <p class="muted">Build the International Space Station before the other teams.</p>
  <label for="jname">Your name</label><input id="jname" maxlength="24" autocomplete="off">
  <label for="jteam">Team name</label><input id="jteam" maxlength="24" autocomplete="off">
  <div id="teamlist"></div>
  <div id="codewrap" class="hidden"><label for="jcode">Class code</label><input id="jcode" maxlength="40" autocomplete="off"></div>
  <p class="muted">Type a new team name to create a team, or click an existing team to join it.
     The first person on a team becomes its <b>CEO</b>. Teams have 2 to 6 players.</p>
  <button class="primary" id="joinbtn">Join Game</button>
  <div id="joinerr"></div>
</div>

<div id="game" class="hidden">
  <header>
    <h1 id="year">Lobby</h1>
    <span class="pill" id="credits">Credits: 0</span>
    <span class="pill" id="launches">Launches: 0</span>
    <span id="dice" class="muted"></span>
    <span class="spacer"></span>
    <button id="ceoalert" class="hidden">🏛️ Boardroom decision needed</button>
    <span id="timer"></span>
    <button class="go" id="endyear" disabled>End Year</button>
    <a id="dl" href="#"><button>Download Team Report</button></a>
  </header>
  <div id="event" class="hidden"></div>
  <div id="members"></div>
  <div id="station"></div>
  <div class="grid3">
    <div class="card"><h3>Modules: launch in this order (click a row to see its parts)</h3>
      <div class="scroll" style="max-height:400px"><table id="mods"></table></div>
      <div id="detail" class="muted">Select a module to see its parts.</div></div>
    <div class="card"><h3>Parts Yard <span class="muted" style="font-weight:400">· buy quantity
      <input id="qty" type="number" min="1" max="10" value="1" style="width:56px;padding:2px 4px"></span></h3>
      <div class="scroll" style="max-height:440px"><table id="parts"></table></div>
      <div class="muted" style="font-size:12px;margin-top:4px">“Need” = parts still needed for modules not yet
        assembled. Gray parts aren't available yet.</div></div>
    <div class="stack">
      <div class="card" id="board"><h3>🏛️ Boardroom (CEO only)</h3><div id="boardin"></div></div>
      <div class="card"><h3>🏁 ISS Race</h3><div class="scroll" style="max-height:170px"><table id="race"></table></div>
        <h3 style="margin-top:10px">💰 CEO Wealth Standings (live)</h3><div class="scroll" style="max-height:170px"><table id="ceos"></table></div></div>
    </div>
  </div>
  <div class="grid2">
    <div class="card">
      <div class="tabs" id="tabs">
        <button data-t="log" class="on">Team Log</button><button data-t="chat">Team Chat</button>
        <button data-t="news">Mission News (all teams)</button><button data-t="years">Year Table (lab worksheet)</button>
      </div>
      <div id="t-log" class="feed"></div>
      <div id="t-chat" class="hidden"><div id="chatfeed" class="feed" style="height:152px"></div>
        <div id="chatrow"><input id="chatin" maxlength="300" placeholder="Message your team…"><button id="chatbtn">Send</button></div></div>
      <div id="t-news" class="feed hidden"></div>
      <div id="t-years" class="scroll hidden" style="height:190px"><table id="years"></table></div>
    </div>
  </div>
</div>

<div id="final" class="modal hidden"><div class="box">
  <h2>🏆 Final Results</h2>
  <pre id="finaltext"></pre>
  <div style="display:flex;gap:8px;justify-content:flex-end">
    <a id="dl2" href="#"><button class="primary">Download Team Report</button></a>
    <button onclick="document.getElementById('final').classList.add('hidden')">Close</button></div>
</div></div>
<div id="status" class="hidden"></div>

<script>
const D = /*DATA*/;
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = x => "$" + Number(x).toFixed(1) + "M";
const ordinal = n => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
const placeLabel = n => (["", "🥇 ", "🥈 ", "🥉 "][n] || "") + ordinal(n);
let token = localStorage.getItem("issrace_token");
let V = null, es = null, selMod = null, deadline = null, finalShown = false, boardKey = null, statusTimer = null;

function toast(msg, err) {
  const s = $("status"); s.textContent = msg; s.className = err ? "err" : "";
  clearTimeout(statusTimer); statusTimer = setTimeout(() => s.classList.add("hidden"), err ? 5000 : 2500);
}

// ---------------------------------------------------------------- join
async function loadTeams() {
  if (!$("game").classList.contains("hidden")) return;
  try {
    const r = await (await fetch("/api/teams")).json();
    const tl = $("teamlist");
    tl.innerHTML = r.teams.length ? "<span class='muted'>Existing teams: </span>" + r.teams.map(t =>
      `<button class="small" ${t.full ? "disabled" : ""} data-team="${esc(t.name)}">${esc(t.name)} (${t.members})</button>`).join("") : "";
    tl.querySelectorAll("button").forEach(b => b.onclick = () => { $("jteam").value = b.dataset.team; });
    if (r.phase !== "lobby") $("joinerr").textContent = "The game is in progress. You can still join an existing team.";
  } catch (e) {}
}
async function join() {
  $("joinerr").textContent = "";
  const r = await post("/api/join", {name: $("jname").value, team: $("jteam").value, code: $("jcode").value});
  if (r.error) { $("joinerr").textContent = r.error; return; }
  token = r.token; localStorage.setItem("issrace_token", token); start();
}
$("joinbtn").onclick = join;
if (D.needCode) $("codewrap").classList.remove("hidden");
["jname","jteam","jcode"].forEach(id => $(id).addEventListener("keydown", e => { if (e.key === "Enter") join(); }));

async function post(url, obj) {
  try {
    const res = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(obj)});
    const j = await res.json();
    if (j.reset) resetSession(j.error);
    return j;
  } catch (e) { return {error: "Can't reach the game server. Check your internet connection."}; }
}
async function act(msg) {
  const r = await post("/api/action", Object.assign({token}, msg));
  if (r.error) toast(r.error, true);
  return r;
}
function resetSession(msg) {
  if (es) es.close();
  localStorage.removeItem("issrace_token"); token = null;
  $("game").classList.add("hidden"); $("join").classList.remove("hidden");
  $("joinerr").textContent = msg || "";
}

// --------------------------------------------------------------- stream
function start() {
  $("join").classList.add("hidden"); $("game").classList.remove("hidden");
  $("dl").href = $("dl2").href = "/api/report?token=" + encodeURIComponent(token);
  if (es) es.close();
  es = new EventSource("/api/stream?token=" + encodeURIComponent(token));
  es.onmessage = e => render(JSON.parse(e.data));
  es.onerror = async () => {
    toast("Connection lost - reconnecting…", true);
    try {
      const r = await fetch("/api/me?token=" + encodeURIComponent(token));
      if (r.status === 401) resetSession("Your session ended (the instructor started a new game or the server restarted). Please join again.");
    } catch (e) {}
  };
}

// --------------------------------------------------------------- render
function setFeed(el, lines) {
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 30;
  const txt = lines.join("\n");
  if (el.textContent !== txt) { el.textContent = txt; if (atBottom || !el.dataset.init) el.scrollTop = el.scrollHeight; el.dataset.init = 1; }
}

function render(v) {
  V = v; const t = v.team, playing = v.phase === "playing", yr = v.year;
  deadline = v.timer_left != null ? Date.now() + v.timer_left * 1000 : null;
  if (deadline == null) $("timer").textContent = "";
  $("year").textContent = v.phase === "lobby" ? "Lobby: waiting for the instructor to start" : v.phase === "over" ? "GAME OVER" : "Year " + yr;
  $("credits").textContent = "Credits: " + t.credits;
  $("launches").textContent = `Launches left: ${t.launches_left} of ${t.launches_allowed}`;
  $("dice").textContent = playing && t.rolls[0] ? `🎲 launch roll ${t.rolls[0]}, budget roll ${t.rolls[1]} (+${t.budget} cr)` : "";
  const ev = $("event");
  if (t.finished) { ev.classList.remove("hidden"); ev.innerHTML = `<b>🎉 STATION COMPLETE in year ${t.finish_year}!</b> Your team finished #${t.rank}.`; }
  else if (playing && t.event) { ev.classList.remove("hidden"); ev.innerHTML = `<b>EVENT CARD: ${esc(t.event.title)}.</b> ${esc(t.event.text)}`; }
  else ev.classList.add("hidden");
  $("members").innerHTML = `<b>Team ${esc(t.name)}</b>: ` + t.members.map(m => esc(m.name) + (m.ceo ? " (CEO)" : "") +
    (m.online ? "" : " <i>[offline]</i>") + (m.name === v.me.name ? " ← you" : "")).join(", ") +
    (t.members.length < D.minTeam ? ` <span style="color:var(--red)">(teams need at least ${D.minTeam} players)</span>` : "");
  const eb = $("endyear");
  if (playing && !t.finished) { eb.disabled = false; eb.textContent = t.ended_year ? "✔ Year ended (click to reopen)" : "End Year " + yr; eb.className = t.ended_year ? "" : "go"; }
  else { eb.disabled = true; eb.textContent = "End Year"; eb.className = "go"; }

  // station
  $("station").innerHTML = D.modules.map((m, i) => {
    const c = i < t.stage ? "done" : t.assembled.includes(i) ? "asm" : i === t.stage ? "next" : "";
    return `<div class="${c}" title="${esc(m.name)}">${i + 1}. ${esc(m.short)}</div>`;
  }).join("");

  // modules
  const inv = t.inventory;
  let h = "<tr><th>#</th><th>Module</th><th class=c>Parts</th><th class=c>Launch cr</th><th>Action</th></tr>";
  D.modules.forEach((m, i) => {
    const need = Object.values(m.parts).reduce((a, b) => a + b, 0);
    const have = Object.entries(m.parts).reduce((a, [p, n]) => a + Math.min(inv[p] || 0, n), 0);
    let cls = "", action = "";
    if (i < t.stage) { cls = "launched"; action = "✔ Launched"; }
    else if (t.assembled.includes(i)) {
      cls = "ready";
      if (i === t.stage) action = t.launches_left > 0 ? `<button class="go small" data-a="launch" data-m="${i}">🚀 LAUNCH</button>` : "Ready (no launches left)";
      else action = `Assembled, waits for #${t.stage + 1}`;
    } else {
      if (i === t.stage) cls = "nextup";
      const missing = Object.entries(m.parts).filter(([p, n]) => (inv[p] || 0) < n);
      const late = missing.filter(([p]) => t.part_avail[p] > yr).map(([p]) => t.part_avail[p]);
      if (!missing.length) action = `<button class="primary small" data-a="assemble" data-m="${i}">Assemble</button>`;
      else if (late.length && playing) action = `<span class=muted>Parts avail. year ${Math.max(...late)}</span>`;
      else { const cost = missing.reduce((a, [p, n]) => a + (n - (inv[p] || 0)) * t.part_cost[p], 0);
        action = `<button class="small" data-a="buy_module" data-m="${i}">Buy missing (${cost} cr)</button>`; }
    }
    if (!playing || t.finished) action = action.startsWith("<button") ? (i === t.stage && t.assembled.includes(i) ? "Ready to launch" : "-") : action;
    h += `<tr class="${cls} ${selMod === i ? "sel" : ""}" data-row="${i}"><td>${i + 1}</td><td>${esc(m.name)}</td>
      <td class=c>${i < t.stage ? "-" : t.assembled.includes(i) ? need + "/" + need : have + "/" + need}</td><td class=c>${t.launch_cost[i]}</td><td>${action}</td></tr>`;
  });
  $("mods").innerHTML = h;
  showDetail();

  // parts
  const needTot = {};
  D.modules.forEach((m, i) => { if (i >= t.stage && !t.assembled.includes(i)) for (const [p, n] of Object.entries(m.parts)) needTot[p] = (needTot[p] || 0) + n; });
  h = "<tr><th>Part</th><th>Description</th><th>Color</th><th class=c>Cost</th><th class=c>Avail</th><th class=c>Own</th><th class=c>Need</th><th></th></tr>";
  for (const p of D.partOrder) {
    const [color, , desc] = D.parts[p], own = inv[p] || 0, need = Math.max(0, (needTot[p] || 0) - own), av = t.part_avail[p];
    const na = av > yr;
    h += `<tr class="${na ? "na" : need ? "need" : ""}"><td>#${esc(p)}</td><td>${esc(desc)}</td><td>${esc(color)}</td>
      <td class=c>${t.part_cost[p]}</td><td class=c>${av}</td><td class=c>${own}</td><td class=c>${need}</td>
      <td><button class="small" data-buy="${esc(p)}" ${na || !playing || t.finished ? "disabled" : ""}>Buy</button></td></tr>`;
  }
  $("parts").innerHTML = h;

  // leaderboards
  const lb = v.leaderboard;
  const race = [...lb].sort((a, b) => (a.finished ? 0 : 1) - (b.finished ? 0 : 1) || (a.rank || 0) - (b.rank || 0) || b.stage - a.stage || a.team.localeCompare(b.team));
  $("race").innerHTML = "<tr><th>#</th><th>Team</th><th class=c>Stage</th><th>Status</th></tr>" + race.map((r, i) =>
    `<tr class="${r.team === t.name ? "mine" : ""}"><td>${i + 1}</td><td>${esc(r.team)}</td><td class=c>${r.stage}/${D.stages}</td><td>${
      r.finished ? "🏁 Done yr " + r.finish_year : playing ? (r.ended ? "Year ended" : "Building…") : "-"}</td></tr>`).join("");
  $("ceos").innerHTML = "<tr><th>Place</th><th>CEO</th><th>Team</th><th class=c>Wealth</th><th class=c>Scandals</th></tr>" +
    [...lb].sort((a, b) => a.ceo_place - b.ceo_place || a.team.localeCompare(b.team)).map(r =>
    `<tr class="${r.team === t.name ? "mine" : ""}"><td>${placeLabel(r.ceo_place)}</td><td>${esc(r.ceo)}</td><td>${esc(r.team)}</td><td class=c>${money(r.wealth)}</td><td class=c>${r.scandals}</td></tr>`).join("");

  setFeed($("t-log"), t.log); setFeed($("chatfeed"), t.chat); setFeed($("t-news"), v.news);
  $("years").innerHTML = "<tr>" + D.columns.map(c => `<th>${esc(c)}</th>`).join("") + "</tr>" + t.year_rows.map(r =>
    `<tr><td>${r.year}</td><td>${r.start}</td><td>${r.budget}</td><td>${r.spent}</td><td>${r.adj}</td><td>${r.end}</td><td>${r.allowed}</td><td>${r.made}</td><td>${r.parts}</td><td>${esc(r.assembled.join(", ") || "-")}</td><td>${r.stage}</td></tr>`).join("");

  renderBoard(v);
  $("ceoalert").classList.toggle("hidden", !(v.ceo && v.ceo.dilemma));
  if (v.phase === "over" && !finalShown) { finalShown = true; $("finaltext").textContent = v.final_report || ""; $("final").classList.remove("hidden"); }
}

function showDetail() {
  if (!V || selMod == null) return;
  const m = D.modules[selMod], t = V.team;
  $("detail").innerHTML = `<b>${esc(m.name)}</b>, launch #${selMod + 1}, launch cost ${t.launch_cost[selMod]} cr.<br>Parts: ` +
    Object.entries(m.parts).map(([p, n]) => `#${esc(p)} ${esc(D.parts[p][2])} ×${n} (own ${t.inventory[p] || 0}, ${t.part_cost[p]} cr each, avail. yr ${t.part_avail[p]})`).join("; ");
}

function renderBoard(v) {
  const c = v.ceo, t = v.team, d = c && c.dilemma;
  const key = JSON.stringify([!!c, d && d.id, v.phase, c && !d ? c : null, c && c.place, c && c.of, t.ceo, t.pending_decision, v.year]);
  if (key === boardKey) return; boardKey = key;
  const b = $("boardin");
  if (!c) {
    b.innerHTML = `<p><b>Your CEO is ${esc(t.ceo)}.</b></p><p class=muted>About every other year (at random), your CEO faces a confidential boardroom decision.
      You'll see its effect on the program in the team log, but the decisions themselves are revealed only when the game ends.</p>` +
      (t.pending_decision && v.phase === "playing" ? `<p style="color:#e65100">Waiting for the CEO's decision this year…</p>` : "");
    return;
  }
  const yr = v.year;
  let h = `<div class="wealth">Your wealth: ${money(c.wealth)}</div>
    ${c.place ? `<div style="font-weight:700">CEO standings: ${placeLabel(c.place)} of ${c.of}</div>` : ""}
    <div class=muted>Investigation risk: <b>${esc(c.investigation_risk)}</b> · Quality risk: <b>${esc(c.quality_risk)}</b> · Integrity: <b>${c.integrity >= 0 ? "+" : ""}${c.integrity}</b></div>`;
  if (d) {
    h += `<h4>${esc(d.title)}</h4><div>${esc(d.text)}</div>` + d.options.map((o, i) =>
      `<label class="opt"><input type="radio" name="opt" value="${i}">${esc(o)}</label>`).join("") +
      `<button class="primary" id="decide">Make Decision</button>`;
    b.innerHTML = h;
    $("decide").onclick = () => {
      const sel = document.querySelector("input[name=opt]:checked");
      if (!sel) return toast("Choose an option first.", true);
      act({type: "decide", id: d.id, option: +sel.value});
    };
  } else {
    const lr = c.last_result;
    if (lr) h += `<h4>Last decision: ${esc(lr.title)}</h4><div>You chose: ${esc(lr.choice)}${lr.auto ? " <i>(board default; time ran out)</i>" : ""}</div><div class=muted>${esc(lr.result)}</div>`;
    h += `<p class=muted>${v.phase === "playing" ? (lr && lr.year === yr ? "" : "No boardroom matter this year. ") + "Boardroom cards arrive at random, about every other year, at the start of a year." : ""}</p>`;
    const bd = Object.entries(c.breakdown).filter(([, x]) => Math.abs(x) > 0.001).map(([k, x]) => `${esc(k)} ${money(x)}`).join(" · ");
    if (bd) h += `<div class=muted style="font-size:12px">Wealth sources: ${bd}</div>`;
    b.innerHTML = h;
  }
}

// --------------------------------------------------------------- events
$("mods").addEventListener("click", e => {
  const btn = e.target.closest("button[data-a]");
  if (btn) { act({type: btn.dataset.a, module: +btn.dataset.m}); return; }
  const row = e.target.closest("tr[data-row]");
  if (row) { selMod = +row.dataset.row; document.querySelectorAll("#mods tr").forEach(r => r.classList.toggle("sel", r === row)); showDetail(); }
});
$("parts").addEventListener("click", e => {
  const btn = e.target.closest("button[data-buy]");
  if (btn) act({type: "buy", part: btn.dataset.buy, qty: Math.max(1, Math.min(10, parseInt($("qty").value) || 1))});
});
$("ceoalert").onclick = () => $("board").scrollIntoView({behavior: "smooth", block: "center"});
$("endyear").onclick = () => act({type: V && V.team.ended_year ? "reopen_year" : "end_year"});
$("tabs").addEventListener("click", e => {
  const b = e.target.closest("button[data-t]"); if (!b) return;
  document.querySelectorAll("#tabs button").forEach(x => x.classList.toggle("on", x === b));
  ["log", "chat", "news", "years"].forEach(k => $("t-" + k).classList.toggle("hidden", k !== b.dataset.t));
  const f = b.dataset.t === "chat" ? $("chatfeed") : $("t-" + b.dataset.t); f.scrollTop = f.scrollHeight;
});
function sendChat() { const v = $("chatin").value.trim(); if (v) { act({type: "chat", text: v}); $("chatin").value = ""; } }
$("chatbtn").onclick = sendChat; $("chatin").addEventListener("keydown", e => { if (e.key === "Enter") sendChat(); });
setInterval(() => { if (deadline != null) { const s = Math.max(0, Math.round((deadline - Date.now()) / 1000));
  $("timer").textContent = `⏱ ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} left`; } }, 500);
setInterval(loadTeams, 3000); loadTeams();
if (token) start();
</script></body></html>
""".replace("/*CSS*/", COMMON_CSS)


# =============================================================================
# INSTRUCTOR DASHBOARD PAGE
# =============================================================================

HOST_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ISS Race - Instructor</title>
<style>
/*CSS*/
#wrap{padding:12px;max-width:1500px;margin:0 auto}
#joinbox{display:flex;align-items:center;gap:18px;flex-wrap:wrap;background:#0d47a1;color:#fff;border-radius:12px;padding:14px 18px}
#joinbox .big{font-size:34px;font-weight:800;letter-spacing:.5px;user-select:all}
#joinbox button{background:#fff;color:#0d47a1;font-weight:700}
#phase{font-size:22px;font-weight:800;margin-left:auto}
#controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}
#controls input{width:80px}
.grid{display:grid;grid-template-columns:2fr 1fr;gap:12px}
#ceobox{margin-top:12px}
#ceos td,#ceos th{font-size:16px;padding:6px 10px}
#ceos tr.lead td{background:#fff8e1;font-weight:700}
#teams td,#teams th{font-size:13px}
.small-team td{background:#ffebee}
.done td{background:#e8f5e9}
.off{color:#9aa4ae;font-style:italic}
.feed{height:420px}
#reportbox{margin-top:12px}
#reportbox pre{max-height:520px;overflow:auto;background:var(--pale);padding:10px;border-radius:8px;font-size:12px}
@media (max-width:1100px){.grid{grid-template-columns:1fr}}
</style></head><body><div id="wrap">
<div id="joinbox">
  <div>Students open this address in any web browser:<div class="big" id="url"></div></div>
  <button id="copy">Copy</button>
  <div id="codebox" class="hidden">Class code:<div class="big" id="code"></div></div>
  <div id="phase">LOBBY</div>
</div>
<div id="controls">
  <label>Year timer (sec, 0 = teams click End Year) <input id="timer" type="number" min="0" max="3600" step="15"></label>
  <label>Max years <input id="maxy" type="number" min="1" max="500"></label>
  <button id="apply">Apply Settings</button>
  <button class="go" id="start">▶ START GAME</button>
  <button id="force">Force End Year</button>
  <button id="end">End Game &amp; Show Results</button>
  <a id="dl" href="#"><button>Download Results</button></a>
  <button id="newgame">New Game (reset)</button>
  <span id="counts" class="muted"></span>
</div>
<div class="grid">
  <div class="card"><h3>Teams (instructor view, includes hidden CEO data) · click a player to make them CEO</h3>
    <div class="scroll" style="max-height:470px"><table id="teams"></table></div>
    <div class="muted" style="margin-top:6px">Red rows: fewer than <span id="minteam"></span> players. Gray italic names are offline.
      Exposure = scandal chance per year (%). Defect = added launch-failure risk (%).</div></div>
  <div class="card">
    <div class="tabs" id="tabs"><button data-t="news" class="on">Mission News</button><button data-t="ilog">Boardroom Decisions &amp; Scandals</button></div>
    <div id="t-news" class="feed"></div><div id="t-ilog" class="feed hidden"></div></div>
</div>
<div id="ceobox" class="card"><h3>💰 CEO Wealth Standings (live, ranked by current wealth; ties share a place)</h3>
  <div class="scroll" style="max-height:360px"><table id="ceos"></table></div></div>
<div id="reportbox" class="card hidden"><h3 id="reporttitle">Final Results (also saved as a text file in the folder where you ran the game)</h3><pre id="report"></pre></div>
</div>
<div id="status" class="hidden" style="position:fixed;left:50%;bottom:16px;transform:translateX(-50%);padding:8px 16px;border-radius:8px;background:#263238;color:#fff;z-index:40"></div>
<script>
const H = /*DATA*/;
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = x => "$" + Number(x).toFixed(1) + "M";
let V = null, settingsLoaded = false, deadline = null, st = null;
const ordinal = n => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
const placeLabel = n => (["", "🥇 ", "🥈 ", "🥉 "][n] || "") + ordinal(n);
$("url").textContent = H.url; $("minteam").textContent = 2;
if (H.code) { $("code").textContent = H.code; $("codebox").classList.remove("hidden"); }
if (H.cloud) $("reporttitle").textContent = "Final Results (click Download Results to keep a copy; they are cleared when you start a New Game)";
$("newgame").onclick = () => {
  if (confirm("Start a NEW game? This clears every team, score and result. Download the results first if you need them.")) cmd("new_game").then(() => {
    settingsLoaded = false; $("reportbox").classList.add("hidden"); toast("New game ready. Students can join now."); });
};
$("dl").href = "/api/host/report?key=" + encodeURIComponent(H.key);
$("copy").onclick = () => { navigator.clipboard && navigator.clipboard.writeText(H.url); toast("Address copied."); };
function toast(m, err) { const s = $("status"); s.textContent = m; s.style.background = err ? "#c62828" : "#263238"; s.classList.remove("hidden");
  clearTimeout(st); st = setTimeout(() => s.classList.add("hidden"), 3500); }
async function cmd(c, extra) {
  try {
    const r = await (await fetch("/api/host/cmd", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(Object.assign({key: H.key, cmd: c}, extra || {}))})).json();
    if (r.error) toast(r.error, true); else if (c === "settings") toast("Settings applied.");
    return r;
  } catch (e) { toast("Can't reach the game server. Is the host window still open?", true); }
}
$("apply").onclick = () => cmd("settings", {timer: +$("timer").value || 0, max_years: +$("maxy").value || 66});
$("start").onclick = async () => {
  const small = V ? V.teams.filter(t => t.members.length < 2).map(t => t.team) : [];
  if (V && !V.teams.length) return toast("No teams have joined yet.", true);
  if (small.length && !confirm("These teams have fewer than 2 players: " + small.join(", ") + "\n\nStart anyway?")) return;
  await cmd("settings", {timer: +$("timer").value || 0, max_years: +$("maxy").value || 66});
  cmd("start");
};
$("force").onclick = () => { if (confirm("End the current year for every team now?")) cmd("end_year"); };
$("end").onclick = () => { if (V && V.phase === "over") return showReport(); if (confirm("End the game now and publish final results to everyone?")) cmd("end_game"); };
$("tabs").addEventListener("click", e => { const b = e.target.closest("button[data-t]"); if (!b) return;
  document.querySelectorAll("#tabs button").forEach(x => x.classList.toggle("on", x === b));
  ["news", "ilog"].forEach(k => $("t-" + k).classList.toggle("hidden", k !== b.dataset.t)); });
$("teams").addEventListener("click", e => { const n = e.target.closest("[data-p]"); if (!n) return;
  if (confirm(`Make ${n.dataset.p} the CEO of team ${n.dataset.team}?`)) cmd("make_ceo", {team: n.dataset.team, player: n.dataset.p}); });
function feed(el, lines) { const b = el.scrollHeight - el.scrollTop - el.clientHeight < 30, t = lines.join("\n");
  if (el.textContent !== t) { el.textContent = t; if (b || !el.dataset.i) el.scrollTop = el.scrollHeight; el.dataset.i = 1; } }
function showReport() { $("reportbox").classList.remove("hidden"); $("report").textContent = V.final_report || ""; $("reportbox").scrollIntoView({behavior: "smooth"}); }
function render(v) {
  const wasOver = V && V.phase === "over"; V = v;
  if (!settingsLoaded) { $("timer").value = v.timer; $("maxy").value = v.max_years; settingsLoaded = true; }
  deadline = v.timer_left != null ? Date.now() + v.timer_left * 1000 : null;
  if (v.phase !== "playing") $("phase").textContent = v.phase === "lobby" ? "LOBBY" : "GAME OVER";
  $("start").disabled = v.phase !== "lobby"; $("force").disabled = v.phase !== "playing";
  $("counts").textContent = `${v.players} players on ${v.teams.length} teams · ${v.online} connected`;
  $("teams").innerHTML = "<tr><th>Team</th><th>Members (click to make CEO)</th><th class=c>Stage</th><th class=c>Credits</th><th class=c>Launches</th><th>Status</th><th>CEO</th><th class=c>Wealth</th><th class=c>Integrity</th><th class=c>Exposure</th><th class=c>Defect</th><th class=c>Scandals</th></tr>" +
    v.teams.map(t => `<tr class="${t.finished ? "done" : t.members.length < 2 ? "small-team" : ""}"><td><b>${esc(t.team)}</b></td><td>${
      t.members.map(m => `<a href="#" data-p="${esc(m.name)}" data-team="${esc(t.team)}" class="${m.online ? "" : "off"}">${esc(m.name)}</a>${m.ceo ? "★" : ""}`).join(", ")}</td>
      <td class=c>${t.stage}/16</td><td class=c>${t.credits}</td><td class=c>${t.launches}</td><td>${esc(t.status)}</td><td>${esc(t.ceo)}</td>
      <td class=c>${money(t.wealth)}</td><td class=c>${t.integrity}</td><td class=c>${t.exposure}</td><td class=c>${t.defect}</td><td class=c>${t.scandals}</td></tr>`).join("");
  $("ceos").innerHTML = v.ceos.length ? "<tr><th>Place</th><th>CEO</th><th>Team</th><th class=c>Wealth</th><th class=c>Scandals</th></tr>" +
    v.ceos.map(c => `<tr class="${c.place === 1 && v.phase !== "lobby" ? "lead" : ""}"><td>${placeLabel(c.place)}</td><td>${esc(c.ceo || "-")}</td><td>${esc(c.team)}${c.finished ? " 🏁" : ""}</td>
      <td class=c>${money(c.wealth)}</td><td class=c>${c.scandals}</td></tr>`).join("") : "<tr><td class=muted>CEOs will appear here as teams join.</td></tr>";
  feed($("t-news"), v.news); feed($("t-ilog"), v.ilog.length ? v.ilog : ["Boardroom decisions will appear here once the game starts."]);
  if (v.phase === "over" && !wasOver) showReport();
}
setInterval(() => { if (V && V.phase === "playing") { let s = "";
  if (deadline != null) { const x = Math.max(0, Math.round((deadline - Date.now()) / 1000)); s = `  ⏱ ${Math.floor(x / 60)}:${String(x % 60).padStart(2, "0")}`; }
  $("phase").textContent = "YEAR " + V.year + s; } }, 500);
const es = new EventSource("/api/host/stream?key=" + encodeURIComponent(H.key));
es.onmessage = e => render(JSON.parse(e.data));
es.onerror = () => toast("Lost connection to the game server. Is the host window still open?", true);
</script></body></html>
""".replace("/*CSS*/", COMMON_CSS)


if __name__ == "__main__":
    main()
