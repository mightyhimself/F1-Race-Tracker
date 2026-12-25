# F1 Race Tracker
**GitHub Project Link:** https://github.com/mightyhimself/F1-Race-Tracker

**Team Members:**
+ Grozea Rares Stefan
+ Honciu Vlad George

**Short App Description:**
F1 Race Tracker is an interactive web application built for showcasing F1 races and analyzing different stats about the drivers, their lap times, tyre strategies used and weather conditions. We gather all this data using the OpenF1 API, then process it for different charts and comparisons. The features of the app are:
+ **Session Selector:** this is the front page of the app. Here the user can select the season (2023–2026), race and session they want to see stats about. Then it shows different options, based on the type of session chosen.
+ **2D Race Map (only available for Races & Sprints):** the user can choose a specific event and a max 10 lap range to see how the race unfolded. They can choose to see all the drivers or highlight their favourite one. The user can also select the speed of the animation: 1x, 2x, 4x or 8x. The active number of cars and top 3 drivers are also displayed on screen.
+ **Head-to-Head Comparisons:** here the user can select two drivers and choose each driver's lap to compare against each other. Then a map of the circuit is shown, divided into 25 equal distance segments. Each one is colored based on which driver was faster in that segment (red - 1st driver, blue - 2nd driver). The user can hover over each segment to see more comparisons about the drivers' stats like Lap Delta, Avg Speed, Avg Throttle, Braking % and Min Gear used. The user can also see how many sectors each driver won and who was faster overall on the chosen laps.
+ **Race Strategy & Pace:** this page shows different stats and charts, like what tyre strategy each driver used throughout the session. Depending on the session chosen, different graphs will appear. *For Qualifying*, there is a chart showing the best lap for each driver in Q1, Q2 and Q3, so we can see who was eliminated in each stage and how the drivers improved, plus another chart showing the gap to the fastest driver in each stage. *For Races, Sprints and Free Practices,* alongside the tyre strategy chart, there is also a Race Pace Consistency chart showing stats about how consistent each driver was, like their best lap time and median lap time (the user can hover over any driver's box to see more stats). If the session is a *Race or Sprint*, the page also features a Position Changes chart, letting the user see how the leaderboard changed lap by lap.
+ **Weekend Statistics:** has a table featuring every driver's best time for each sector (S1, S2 and S3) and their ideal lap time vs their actual best lap time. The user can sort the table by the drivers' position, actual best lap time, each sector's time, the ideal best time or the gap to ideal. There is also a Top Speeds chart displaying the highest recorded speed for every driver at the speed trap. The last section shows various information about the weather.

**Technologies used:**
+ Backend: Python 3, Flask (Blueprints, Jinja2), Requests
+ Data Processing: Pandas, NumPy
+ Charts: Plotly, Dash
+ Frontend: HTML5, CSS3, Bootstrap 5.3, JavaScript
+ Data Source: OpenF1 API (https://openf1.org)
+ Containerization: Docker

**App Screenshots:**

*Session Selector:*
![Session Selector](Screenshots/home.png)

*2D Race Map:*
![2D Race Map](Screenshots/race-map.png)

*Head-to-Head Comparisons:*
![Head-to-Head Comparisons](Screenshots/head-to-head.png)

*Race Strategy & Pace:*
![Race Strategy & Pace](Screenshots/race-strategy.png)

*Weekend Statistics:*
![Weekend Statistics](Screenshots/weekend-stats.png)

**Contributions:**
+ Grozea Rares Stefan: core layout & UI (`templates/base.html`, `templates/index.html`, `static/css/style.css`, `static/js/selector.js`), `routes/main.py`, Head-to-Head feature (`data/head_to_head.py`, `charts/h2h_charts.py`, `dash_apps/h2h_app.py`, `templates/head_to_head.html`), 2D Race Map feature (`data/race_map.py`, `charts/map_charts.py`, `dash_apps/race_map_app.py`, `templates/race_map.html`).
+ Honciu Vlad George: project setup (`app.py`, `config.py`, `requirements.txt`, `charts/theme.py`), Weekend Statistics feature (`data/weekend_stats.py`, `charts/weekend_charts.py`, `templates/weekend_stats.html`), Race Strategy & Pace feature (`data/strategy.py`, `charts/strategy_charts.py`, `templates/strategy.html`), Docker setup.
+ Common: `data/loader.py`, `routes/analysis.py`.

**Difficulties encountered:**
+ Initially we wanted to use the FastF1 Python library, but it required premium F1TV access to work properly, so we switched to the OpenF1 REST API instead which is free.
+ OpenF1 limits how many requests can be made per second. When opening the Dash pages, multiple callbacks ran at the same time and quickly triggered `429 Too Many Requests` errors. To fix this, we added a local JSON cache on disk (so each endpoint is only downloaded once), only kept the last 3 loaded sessions in memory and used a thread lock for the requests.
+ The timing and GPS data from the API wasn't always clean: lap 1 sometimes missed its start time, GPS coordinates can have multiple (0, 0) points before the cars start moving or brief frozen moments and some qualifying results had text like "RT" instead of a position number. We solved this by estimating lap 1's start from lap 2 when needed, filtering out (0, 0) points, cleaning up short frozen GPS data and parsing positions safely.
+ Loading GPS coordinates for a full 60–70 lap race with 20+ cars made the page very slow and lagged the browser. Also, changing the lap range or playback speed in Dash sometimes left Plotly stuck on the old animation. We solved this by limiting playback to a maximum of 10 laps at a time, adjusting the time step between frames and giving the graph a new ID on reload so the animation resets properly.
+ The API only gives us raw driver positions and telemetry at different timestamps, so we had to use several mathematical methods and tricks to process the data. For the 2D Race Map we used linear interpolation to align the cars in time. For Head-to-Head, we calculated the distance covered by the cars from speed and time and interpolated both drivers onto common distance points.
+ The API doesn't provide a circuit layout, so we had to draw the track from a real lap's GPS data. Incomplete laps or pit-out laps produced broken maps, so we solved this by only accepting laps with at least 95% GPS coverage.
+ For analyzing and displaying different statistics, we had to dive deeper into the F1 world and used the 107% rule (or 115% for rainy conditions) to keep only clean laps and filter out pit stops and Safety Car laps. Also we needed to compute averages, medians, ideal lap times, etc. for the different charts we used. 
+ The lap data doesn't specify whether a qualifying lap belongs to Q1, Q2 or Q3. We determined this from the finish flag times and from the two longest breaks between laps.
+ Races, Practice sessions and Qualifying sessions all have different structures and the number of drivers changes throughout the years, so the charts vary. We solved this by detecting the session type automatically on the Strategy page: showing Tyre Strategy and Pace Consistency for Practice, adding the Position Changes chart for Race and Sprint and showing dedicated Q1 / Q2 / Q3 Progression and Gaps charts for Qualifying.
+ Working in parallel on separate Git branches led to merge conflicts and duplicated functions in shared files like `data/loader.py` and `routes/analysis.py`. We had to discuss our implementations and resolve the conflicts together. 

**How to Run:**
1. Build the Docker image:
   `docker build -t f1-race-tracker .`
2. Start the container:
   `docker run --rm -p 5000:5000 f1-race-tracker`
3. Open the app in your browser at `http://localhost:5000`
