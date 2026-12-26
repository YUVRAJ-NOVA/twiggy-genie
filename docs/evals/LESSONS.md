## What failed, and what we changed

**"Make it 1000" changed the budget.** In a real chat, someone had pav bhaji in the cart and said "make it 1000". Genie offered a budget of ₹1,000, then said that it had put 50 in the cart, which was not true. The model had only the words of the chat, not the bill on the screen. Now every message carries what the person saw, quantities are read by code, and a sentence that claims something our code has not done is dropped. The whole chat is a test: `backend/tests/test_conversation.py`.

**"Yes" ordered something that was no longer the topic.** A bill was open, then came "where is my order" and "cancel it please", and then "yes". That placed the order. Now a yes counts only directly after the question. Later, only words that name the action, such as "order it", still mean the bill.

**"Make my limit 800" became the address.** Genie had just asked for the address, and took the next message for it. Now a message counts as an address only if it sounds like a place, and the person always sees it before it is saved.

**An upset person waited 77 seconds.** Messages from upset people go to a larger model. Three of those were busy, one after the other. Now only one large model gets a try, for 10 seconds at most, and a model that was too slow is left alone for 3 minutes.

**"Is it healthy?" got a friendly guess.** Fruit custard was called a light choice. Now the model reads how each food is made, and a search for "healthy" leaves out what is fried or sweet.

**The first run had 39 of 40, and the judge was too kind.** We read every answer. For "jain food, gluten free" in Chennai, Genie said "we do not have any Jain dishes" and showed a jain salad next to it. The judge had passed that. Now code drops a "we do not have any" while the search has results, and the judge fails it.

**A restaurant that does not exist.** "Order from Spice House 7" was the one failure: Genie asked "did you mean one of these?" and then showed "Dinner in 30 minutes". Now code answers it, with real restaurants that are open in this city, similar names first.

**8 seconds for an answer.** An order needed two calls to the model: one to choose the dish, and one only to say why. Now the reason comes together with the choice.

**Four sentences nobody would say.** The second run had 40 of 40, and we read it anyway. "Something spicy, I am vegetarian" got a good dish with the words "it is like that already", which was about the diet. "Jeera Rice or Jeera Rice" were two sizes of one dish. "Fruit Custard is a nice fruit custard" says nothing. And "I don't have specific Jain labels" was wrong, because every dish on the screen had passed the jain check. The first and the last are now stopped by code, and the prompt has a line for the other two.

**A fish allergy that ended in silence.** The dataset has no label for fish; Fish Fry lists no allergens at all. "I am allergic to fish" hid it in that one search and said nothing, and the next message could offer it again. We found this by checking a sentence in our own README. Now the whole chat leaves such dishes out, and code says that the menus have no label for fish.

**An open kitchen that was called closed.** "Chinese food, I am allergic to soy" passed in Bengaluru, where Genie said "there are no Chinese restaurants open right now". Three were open. The real reason was the soy. Nothing unsafe was shown, so neither the contest's check nor ours noticed. Now code compares such a sentence with the menu and says the true reason instead, the tool tells every assistant the same, and the judge fails the old answer.

**38 of 40, and three more that should have failed.** Google's models were busy that evening; twelve times none of them answered and the wish was played again. Two answers failed. One person with an egg allergy asked for egg fried rice and only read "this is what I found for you" above some other rice. One asked for Chinese food and only read "I already keep soy away from you". Both dishes were safe, but nobody said why the wish was not. Now code gives the reason itself if the model leaves it out or does not answer: "None of those is safe for you here. The reason: egg."

Reading the other 38 showed three wrong claims that had passed: twice "we do not have a Jain filter", and "we do not have any Chinese cuisine open" while a Chinese kitchen was open. Code stops them now and the judge fails them. We held all 120 answers of the three runs against the new rules. They catch six wrong sentences and no right one. Genie also waits 5 seconds for a busy model instead of 8 before it asks the next.
