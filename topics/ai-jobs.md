---
title: AI and jobs
order: 8
cadence_days: 7
enabled: true
feeds:
  - https://www.hiringlab.org/feed/
  - https://www.ft.com/work-careers?format=rss
  - https://www.theguardian.com/business/economics/rss
  - https://www.theguardian.com/technology/artificialintelligenceai/rss
  - https://www.technologyreview.com/topic/artificial-intelligence/feed
  - https://www.computerweekly.com/rss/IT-careers-and-IT-skills.xml
  - https://www.theregister.com/headlines.atom
  - https://sifted.eu/feed
  - https://tech.eu/feed/
  - https://newsletter.pragmaticengineer.com/feed
  - https://www.personneltoday.com/feed/
  - https://feeds.elpais.com/mrss-s/pages/ep/site/cincodias.elpais.com/portada
  - https://www.eldiario.es/rss/economia/
  - https://feeds.nos.nl/nosnieuwseconomie
  - https://www.dutchnews.nl/feed/
  - https://nltimes.nl/rss
---
## Scope

How AI is changing work, in two parts:

1. **AI and jobs in general**: evidence on which jobs and tasks AI is automating or
   augmenting, effects on hiring, wages and productivity, layoffs and hiring freezes that
   companies attribute to AI, entry-level and graduate hiring, reskilling, and policy
   responses (EU AI Act provisions on employment, governments, unions, central banks).
2. **The tech job market in Europe**, with a focus on **the UK, Spain and the
   Netherlands**: demand for software engineers, data engineers, data scientists, analysts
   and ML/AI engineers; junior versus senior hiring; salaries and contractor day rates;
   remote and hybrid work; layoffs and hiring at the large employers in each country
   (UK: banks, government digital, big tech London offices; Spain: Madrid and Barcelona
   hubs, consultancies, Telefónica, BBVA, Inditex; Netherlands: ASML, Booking, Adyen,
   ING, Amsterdam scale-ups); visas and tech-talent schemes (UK Global Talent and Skilled
   Worker, Spain's startup law and digital-nomad visa, the Dutch 30% ruling and
   kennismigrant scheme).

## Include

- New research and data: academic papers, central bank and OECD/ILO/IMF studies, ONS,
  INE (Spain), CBS (Netherlands), Eurostat, Indeed Hiring Lab, LinkedIn Economic Graph,
  Adzuna, Stack Overflow and other surveys. Say what was measured, the sample, and the period.
- Company announcements linking headcount to AI, and independent reporting that checks them.
- Weekly cadence: cover the whole week, prioritising data and evidence over commentary.

## Job-market data section

Every update ends with a **Job-market data** section of charts, placed after "In brief"
and before "Coverage notes". Generate it, do not write it by hand:

```bash
uv run scripts/jobs_data.py --out "<your scratch dir>/jobs-data.md"
```

Paste the output into the update unchanged (it contains Mermaid `xychart-beta` blocks, a
legend line under each chart and a table of the latest readings). Then add two to four
bullets of your own directly under the section heading, describing what changed since the
previous update's table (for example "UK software postings rose from 59.3 to 60.6 on the
index"), citing the data source. Describe the numbers; do not attribute movements to AI or
anything else unless a cited source does. If the script fails, say so in Coverage notes and
omit the section rather than writing numbers by hand.

## Exclude

- Generic AI product news with no labour-market angle (covered by the Technology topic).
- Futurist predictions of mass unemployment or job creation without evidence or a named,
  credible source; vendor marketing about "productivity gains".
- Career-advice listicles and "top skills" lists.

## Reporting notes

The causal link between AI and job losses is contested. Keep separate: what the data show
(postings, vacancies, employment), what companies claim about why, and what economists
argue. Note when a layoff attributed to AI coincides with other causes (interest rates,
post-pandemic over-hiring, offshoring). Job-postings data measure advertised demand, not
hires or employment; say so when it matters.

## Sources to favour

Indeed Hiring Lab, Financial Times, The Economist, Reuters, Bloomberg, The Guardian,
Computer Weekly, The Register, Sifted, Tech.eu, The Pragmatic Engineer, MIT Technology
Review, Brookings, NBER/SSRN/arXiv papers, OECD Employment Outlook, ILO, IMF, Bank of
England, Banco de España, De Nederlandsche Bank, CPB, ONS, INE, CBS, Eurostat, REC/KPMG
UK Report on Jobs, Expansión, Cinco Días, El País, El Confidencial, NOS, Het Financieele
Dagblad, NRC, DutchNews, NL Times. Read Spanish and Dutch sources directly; write in English.
