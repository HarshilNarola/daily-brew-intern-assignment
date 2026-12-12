# AI notes

I used Claude Code for this project. I chose what to build and made the main decisions, and it wrote most of the code. It also found many of its own mistakes when it checked its output, so I've said how each one came to light.

## Three things the AI got wrong

### 1. The bot made up an answer

I have a test question the knowledge base can't answer: "Do you have a physical cafe in Bangalore I can visit?" The first version of `brewbuddy.py` found no matching entries but asked the model anyway. It replied that there is no cafe and that Daily Brew is "an online subscription service". Neither is in the knowledge base.

**How it was found:** by reading all 15 answers. The cost table looked great at that point, so the numbers alone would have hidden it.

**Fix:** if no entry matches, the bot doesn't call the model. It says it isn't sure and offers to connect the customer to support.

### 2. The page showed Python code where the product name should be

In the support tool, the Items column showed `<built-in method items of dict object...>` where it should have said "Cold Brew 6-pack x1". The template used `o.items`, but every Python dictionary already has a built-in function called `items`, so the page printed that function.

**How it was found:** by running the app and reading the page. All 27 tests were passing, because none of them checked the product name on the page.

**Fix:** `o['items']`, plus a test that checks the page text.

### 3. It stated things as facts without checking

- It chose a Gemini model that new accounts can't use.
- It wrote in the README that input tokens were 94% of the baseline's cost. The real figure is 87%.
- Later, these notes blamed the 94% on older prices. That was wrong too. The earlier run also works out to 87%.

**How it was found:** the API rejected the model. The percentages were caught by recalculating them from the saved results.

**Fix:** the results table now comes from a script that reads the saved runs, and I checked the model prices on Groq's own pricing table.

## Smaller mistakes

- A customer who asked to cancel a shipped order got "good news, your order is on its way!" The replies now handle cancellations.
- Order DB10660 was flagged as late, but its suggested reply said it was on its way. The two parts of the code counted 7 days differently. They now share one function.
- An instruction meant to fix Hinglish replies made the bot answer an English question in Hindi. The instruction was rewritten and tested again.
- After a rerun, the results table still showed the old grades next to new answers. It now says "regrade needed".
- To stop a test server, it tried to close every Python program on my laptop. The permission check blocked it.

## One decision I made against the AI's advice

Gemini's free tier allowed only 20 requests a day for each model, which wasn't enough for this project. Claude Code recommended adding a card and paying for Gemini, since a full run would cost under ₹5 and the code wouldn't change.

I chose to switch to Groq's free tier. It allows more requests, and anyone reviewing this can run it without paying.

It did mean extra work. The Llama models we planned to use weren't available on my account, so the project uses `gpt-oss-120b` and `gpt-oss-20b`. Those spend hidden reasoning tokens that are billed as output, so reasoning had to be set to low.
