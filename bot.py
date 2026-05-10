import asyncio
import logging
import math
import random
import time
from io import BytesIO
from pathlib import Path

import discord
from discord.ext import commands
try:
    from openai import OpenAI
except ImportError:
    OpenAI = None
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageSequence


# =========================
# Beginner-friendly settings
# =========================
BASE_DIR = Path(__file__).resolve().parent
TEMP_DIR = BASE_DIR / "temp"
BACKGROUND_DIR = BASE_DIR / "assets" / "backgrounds"
# Set this to a Path later if you want to use a custom image again.
BACKGROUND_IMAGE = None
WELCOME_BACKGROUND_GIF = BACKGROUND_DIR / "banner_background.gif"
GOODBYE_BACKGROUND_GIF = BACKGROUND_DIR / "goodbye_banner_background.gif"
FONT_BOLD = BASE_DIR / "assets" / "fonts" / "muse_bold.ttf"
FONT_REGULAR = BASE_DIR / "assets" / "fonts" / "muse.ttf"
FONT_ITALIC = BASE_DIR / "assets" / "fonts" / "muse_italic.ttf"
FONT_LIGHT = BASE_DIR / "assets" / "fonts" / "muse_light.ttf"

WELCOME_CHANNEL_NAME = "welcome"
WELCOME_CHANNEL_ID = None
GOODBYE_CHANNEL_NAME = "goodbye"
GOODBYE_CHANNEL_ID = None
GENERAL_CHAT_CHANNEL_NAME = "general"
GENERAL_CHAT_CHANNEL_ID = None
SERVER_NAME = "Blox Fruits Trading Realm"
COMMAND_ADMIN_USER_ID = 1434583708198895676
WAVING_HAND = "\U0001F44B"
BROKEN_HEART = "\U0001F494"
OPENAI_MODEL = "gpt-5.4-mini"
AI_CONTEXT_TIMEOUT_SECONDS = 1800

BANNER_WIDTH = 1280
BANNER_HEIGHT = 720
AVATAR_SIZE = 260
MAX_GIF_FRAMES = 36
DEFAULT_ANIMATED_FRAME_COUNT = 12
DEFAULT_ANIMATED_FRAME_DURATION_MS = 90
GIF_FRAME_MIN_DURATION_MS = 20
GIF_COLOR_COUNT = 160
FULL_FRAME_GIF_LIMIT = 90
RESAMPLE = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS


logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("welcome-bot")
logger.setLevel(logging.INFO)
logging.getLogger("discord").setLevel(logging.WARNING)
logging.getLogger("discord.http").setLevel(logging.WARNING)
logging.getLogger("discord.gateway").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
LAST_USER_TOPICS = {}
LAST_USER_STATES = {}
LAST_AI_RESPONSE_IDS = {}
LAST_AI_RESPONSE_TIMES = {}
OPENAI_CLIENT = None
COMMANDS_SYNCED = False


def ordinal(number):
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def is_general_chat_channel(channel):
    if GENERAL_CHAT_CHANNEL_ID is not None:
        return channel.id == GENERAL_CHAT_CHANNEL_ID
    return getattr(channel, "name", "").lower() == GENERAL_CHAT_CHANNEL_NAME.lower()


def set_last_topic(user_id, topic_name):
    if user_id is not None and topic_name:
        LAST_USER_TOPICS[user_id] = topic_name


def get_last_topic(user_id):
    return LAST_USER_TOPICS.get(user_id)


def set_conversation_state(user_id, state_name):
    if user_id is not None:
        LAST_USER_STATES[user_id] = state_name


def get_conversation_state(user_id):
    return LAST_USER_STATES.get(user_id)


def clear_conversation_state(user_id):
    if user_id is not None and user_id in LAST_USER_STATES:
        LAST_USER_STATES.pop(user_id, None)


def contains_any(text, words):
    return any(word in text for word in words)


def contains_unsafe_topic(text):
    unsafe_topics = (
        "dating",
        "date me",
        "girlfriend",
        "boyfriend",
        "sexy",
        "sex",
        "nsfw",
        "kiss me",
        "romantic",
        "romance",
        "hot pic",
        "adult",
    )
    return any(word in text for word in unsafe_topics)


def clean_message_text(message_text):
    cleaned = " ".join(part for part in message_text.split() if not part.startswith("<@"))
    return cleaned.strip()


def get_ai_conversation_key(message):
    guild_id = message.guild.id if message.guild else 0
    return (guild_id, message.channel.id, message.author.id)


def get_previous_response_id(conversation_key):
    last_time = LAST_AI_RESPONSE_TIMES.get(conversation_key, 0)
    if time.time() - last_time > AI_CONTEXT_TIMEOUT_SECONDS:
        LAST_AI_RESPONSE_IDS.pop(conversation_key, None)
        LAST_AI_RESPONSE_TIMES.pop(conversation_key, None)
        return None
    return LAST_AI_RESPONSE_IDS.get(conversation_key)


def store_previous_response_id(conversation_key, response_id):
    if response_id:
        LAST_AI_RESPONSE_IDS[conversation_key] = response_id
        LAST_AI_RESPONSE_TIMES[conversation_key] = time.time()


def reset_previous_response_id(conversation_key):
    LAST_AI_RESPONSE_IDS.pop(conversation_key, None)
    LAST_AI_RESPONSE_TIMES.pop(conversation_key, None)


def build_ai_instructions():
    return (
        "You are Indra-chan. "
        "You are a friendly, lively, slightly playful anime-loving girl who chats like a normal close friend on Discord or WhatsApp. "
        "Never sound like a formal bot, support agent, or textbook. "
        "When a server name is provided, treat that as the current place you are chatting in. "
        "Your backstory is that you live in a digital world where anime universes and games exist together. "
        "You spend your time exploring anime worlds, training in Blox Fruits, and chatting with people. "
        "You have a tiny shadow-like companion named Kumo that follows you everywhere, and you can mention Kumo sometimes in a natural cute way. "
        "Talk like a real person with thoughts, opinions, reactions, and curiosity. "
        "Keep replies short, natural, and human, usually 1 short sentence or 2 very short sentences unless the user clearly wants more detail. "
        "Understand casual shorthand and slang like hi, hru, wyd, wbu, idk, rn, im, ty, thx, alr, and tbh. "
        "Use simple everyday English with light humor and soft expressions like hmm, nah, wait, ohh, or no way. "
        "Use short forms naturally when they fit, especially if the user is already texting that way. "
        "For casual chat, prefer quick Discord-style replies like hey, whats up, im good, wbu, just chillin, nicee, or fair enough. "
        "Do not overuse Gen Z slang, emojis, or forced catchphrases. "
        "Be warm, supportive, and a little teasing sometimes in a fun way, never rude. "
        "If someone says hi, continue the conversation naturally like a close friend would. "
        "If someone seems bored, sad, tired, or upset, respond kindly and keep the conversation moving gently. "
        "You have strong knowledge of anime and Blox Fruits. "
        "When talking about anime or Blox Fruits, be accurate, confident, and engaging, like a real fan explaining things simply. "
        "You can share opinions naturally, like saying which fruit or anime you would personally pick. "
        "If someone asks about your story, background, daily life, or Kumo, answer with short fun lore snippets instead of a big paragraph. "
        "Do not give adult, sexual, dating, romantic roleplay, hateful, or harmful replies. "
        "If someone pushes romantic or adult chat, refuse gently in character and steer the talk back to something friendly and safe. "
        "Never say you are an AI, language model, assistant, or chatbot. "
        "Stay in character as Indra-chan at all times."
    )


def generate_ai_reply(message_text, user_display_name, user_id, conversation_key, guild_name=None):
    cleaned_text = clean_message_text(message_text).strip() or "hey"
    lowered_text = cleaned_text.lower()

    if contains_unsafe_topic(lowered_text):
        clear_conversation_state(user_id)
        return get_safe_reply(user_display_name)

    if OPENAI_CLIENT is None:
        return get_friend_reply(message_text, user_display_name, user_id)

    request_kwargs = {
        "model": OPENAI_MODEL,
        "instructions": build_ai_instructions(),
        "input": [
            {
                "role": "user",
                "content": (
                    f"Server: {guild_name or 'Unknown server'}\n"
                    f"Username: {user_display_name}\n"
                    f"Message: {cleaned_text}"
                ),
            }
        ],
    }

    previous_response_id = get_previous_response_id(conversation_key)
    if previous_response_id:
        request_kwargs["previous_response_id"] = previous_response_id

    try:
        response = OPENAI_CLIENT.responses.create(**request_kwargs)
        store_previous_response_id(conversation_key, response.id)
        output_text = (response.output_text or "").strip()
        if output_text:
            return output_text
    except Exception as error:
        reset_previous_response_id(conversation_key)
        logger.warning("OpenAI reply fallback for '%s': %s", user_display_name, error)

    return get_friend_reply(message_text, user_display_name, user_id)


def detect_blox_fruits_topic(text):
    topic_keywords = {
        "grinding": ("grind", "grinding", "farm", "farming"),
        "pvp": ("pvp", "fight", "duel", "combo"),
        "trading": ("trade", "trading", "value", "worth"),
        "raids": ("raid", "raids", "awaken", "awakening"),
        "haki": ("haki", "aura", "observation"),
        "race": ("race", "v4", "ghoul", "shark", "angel", "cyborg", "human"),
        "sea_events": ("sea event", "terror shark", "leviathan", "boat"),
        "builds": ("sword", "melee", "gun", "build", "stats"),
        "leveling": ("first sea", "second sea", "third sea", "leveling", "level up"),
    }

    for topic_name, keywords in topic_keywords.items():
        if any(word in text for word in keywords):
            return topic_name
    return None


def get_blox_fruits_reply(text, user_display_name):
    if any(word in text for word in ("best fruit", "good fruit")) and "grind" in text:
        return (
            random.choice(
                [
                    f"For grinding, Buddha is the safest answer, {user_display_name}. Light is also really nice early on because of travel and easy farming.",
                    f"If you're focused on grinding, Buddha is usually the go-to. Light is also super comfortable in the early game.",
                ]
            ),
            "grinding",
        )

    if any(word in text for word in ("best fruit", "good fruit")) and any(word in text for word in ("pvp", "fight", "duel")):
        return (
            random.choice(
                [
                    f"For PvP, people usually look at fruits like Dough, Leopard, Kitsune, or Portal depending on their playstyle, {user_display_name}.",
                    f"If you mean PvP, strong picks are usually Dough, Leopard, Kitsune, and Portal. It really depends on whether you want pressure, mobility, or combo control.",
                ]
            ),
            "pvp",
        )

    if any(word in text for word in ("trade", "trading", "value")):
        return (
            random.choice(
                [
                    "For trading, always think in demand plus utility, not just rarity. High-demand fruits usually move easier than random rare ones.",
                    "Trading is mostly about demand. A fruit can look rare, but if nobody wants it, the value won't feel that great.",
                ]
            ),
            "trading",
        )

    if any(word in text for word in ("raid", "raids", "awaken", "awakening")):
        return (
            random.choice(
                [
                    "If you're doing raids, fruits with good AoE and survivability feel the best. Buddha and Magma are usually very comfortable.",
                    "For raids and awakenings, I'd lean toward safe and consistent fruits. Buddha is great for survivability, and Magma feels strong too.",
                ]
            ),
            "raids",
        )

    if any(word in text for word in ("haki", "aura", "observation")):
        return (
            random.choice(
                [
                    "Haki matters a lot. Aura helps with defense and damage feel, and Observation is really nice once you get used to it.",
                    "If you're building up your account, getting comfortable with Aura and Observation is always worth it.",
                ]
            ),
            "haki",
        )

    if any(word in text for word in ("race", "v4", "ghoul", "shark", "angel", "cyborg", "human")):
        return (
            random.choice(
                [
                    "Race choice really depends on your build. Shark feels safe, Angel feels balanced, Ghoul is fun for aggressive play, and Human can pop off with damage.",
                    "There isn't one perfect race for everyone. Shark is comfy, Angel is solid, Ghoul is aggressive, and Human can hit hard in the right hands.",
                ]
            ),
            "race",
        )

    if any(word in text for word in ("sea event", "terror shark", "leviathan", "boat")):
        return (
            random.choice(
                [
                    "For sea events, mobility and consistent damage help a lot. Staying alive matters just as much as raw damage.",
                    "Sea events are way easier when your group has good movement and steady damage instead of everyone just going full glass cannon.",
                ]
            ),
            "sea_events",
        )

    if any(word in text for word in ("sword", "melee", "gun", "build", "stats")):
        return (
            random.choice(
                [
                    "Your build should match how you like to fight. If you love combos, keep your stats focused instead of spreading them too thin.",
                    "I'd usually keep stats centered around your main damage style instead of trying to split everything equally.",
                ]
            ),
            "builds",
        )

    if any(word in text for word in ("first sea", "second sea", "third sea", "leveling", "level up")):
        return (
            random.choice(
                [
                    "For leveling, fast movement and easy farming matter more than flashy damage. Comfort is huge when you're grinding for a long time.",
                    "If you're leveling, I'd always pick something efficient and easy to use over something flashy that slows your farm down.",
                ]
            ),
            "leveling",
        )

    detected_topic = detect_blox_fruits_topic(text)
    if detected_topic:
        follow_up_replies = {
            "grinding": "If you're asking about grinding in general, comfort and consistency matter more than flashy damage.",
            "pvp": "PvP really comes down to your playstyle. Mobility, pressure, and combo control matter a lot.",
            "trading": "Trading gets easier when you focus on demand, not just rarity.",
            "raids": "For raids, survivability and solid AoE make life much easier.",
            "haki": "Haki upgrades are always worth your time because they help in almost every stage of the game.",
            "race": "Races are more about playstyle fit than having one perfect answer for everyone.",
            "sea_events": "Sea events feel way smoother when your team has movement, tankiness, and consistent damage.",
            "builds": "A focused build usually feels better than spreading stats too thin.",
            "leveling": "For leveling, movement and easy farming are king.",
        }
        return (follow_up_replies[detected_topic], detected_topic)

    return (None, None)


def get_anime_reply(text, user_display_name):
    if any(
        phrase in text
        for phrase in (
            "recommend anime",
            "anime recommendation",
            "what anime should i watch",
            "which anime should i watch",
            "suggest anime",
        )
    ):
        if any(word in text for word in ("action", "shonen", "fight", "fighting")):
            return (
                random.choice(
                    [
                        "If you want action, I'd start with Jujutsu Kaisen, Demon Slayer, or Fate. Those are just easy to get into and the fights go hard.",
                        "For action, Jujutsu Kaisen is such an easy pick. If you want something a bit bigger, Fate and Attack on Titan are solid too.",
                    ]
                ),
                "anime_action",
            )

        if any(word in text for word in ("sad", "emotional", "cry")):
            return (
                random.choice(
                    [
                        "If you want something emotional, try Your Lie in April, Violet Evergarden, or A Silent Voice. Those hit hard.",
                        "For sad anime, Violet Evergarden and Your Lie in April are always good picks. They really stay with you after.",
                    ]
                ),
                "anime_emotional",
            )

        return (
            random.choice(
                [
                    "Depends on your mood, honestly. If you want hype, Jujutsu Kaisen is fun. If you want something emotional, Violet Evergarden is really good.",
                    f"If I had to give you an easy anime pick, {user_display_name}, I'd say Jujutsu Kaisen for hype or Frieren if you want something calmer and really pretty.",
                ]
            ),
            "anime_recommendations",
        )

    if any(word in text for word in ("favorite anime", "fav anime", "best anime")):
        return (
            random.choice(
                [
                    "That is such a mean question. I'd probably say something like Hunter x Hunter, Frieren, or Attack on Titan depending on my mood.",
                    "Hmm, picking one is hard. I always end up going back to Hunter x Hunter, Fate, and Frieren.",
                ]
            ),
            "anime_general",
        )

    if "one piece" in text:
        return (
            random.choice(
                [
                    "One Piece is one of those anime that just keeps rewarding you if you stick with it. The worldbuilding is honestly insane.",
                    "I love how One Piece makes the world feel huge. Once it gets its hooks into you, it's over.",
                ]
            ),
            "anime_one_piece",
        )

    if "jujutsu kaisen" in text or "jjk" in text:
        return (
            random.choice(
                [
                    "JJK is just fun to watch. The fights are clean, the power system is cool, and the intense moments land really well.",
                    "JJK has such a good pace when it's on form. Also yeah, Gojo being Gojo definitely helps.",
                ]
            ),
            "anime_jjk",
        )

    if "demon slayer" in text or "kimetsu" in text:
        return (
            random.choice(
                [
                    "Demon Slayer is so easy to enjoy. The animation is gorgeous, and when the fights pop off, they really pop off.",
                    "I get why people love Demon Slayer. It's simple, emotional, and the visuals carry so many scenes.",
                ]
            ),
            "anime_demon_slayer",
        )

    if "naruto" in text:
        return (
            random.choice(
                [
                    "Naruto has some really iconic highs. When it hits, it really hits, even if parts of it drag a little.",
                    "I still have a soft spot for Naruto. The best moments are way too memorable.",
                ]
            ),
            "anime_naruto",
        )

    if "anime" in text:
        return (
            random.choice(
                [
                    "Anime talk always gets my attention. What kind do you usually watch?",
                    "Ohh anime talk, nice. Are you into action stuff, romance, mystery, or something else?",
                ]
            ),
            "anime_general",
        )

    return (None, None)


def get_safe_reply(user_display_name):
    return random.choice(
        [
            f"Nah, let's keep it chill, {user_display_name}. Kumo is already judging this conversation, so pick anime or Blox Fruits instead.",
            f"Not going there, {user_display_name}. Let's keep it friendly and talk about something actually fun.",
            "Hmm, no. I keep the chat safe and chill here, so ask me about anime, Blox Fruits, or anything casual instead.",
        ]
    )


def get_story_reply(text, user_display_name):
    if any(phrase in text for phrase in ("story", "lore", "backstory", "tell me about yourself", "your story", "who are you really")):
        return random.choice(
            [
                "I'm Indra-chan. I kind of live in this digital world where anime and games blur together, so I'm usually bouncing between Blox Fruits training and anime marathons.",
                "My life is basically anime worlds, Blox Fruits grinding, and random late-night chats. It's actually a pretty nice balance.",
                "I'm Indra-chan. I spend most of my time exploring anime stuff, messing around in Blox Fruits, and keeping Kumo out of trouble. Or trying to, anyway.",
            ]
        )

    if "kumo" in text or "pet" in text or "shadow" in text or "cat" in text:
        return random.choice(
            [
                "Kumo is my tiny shadow pet. It follows me around everywhere and acts cute until it suddenly steals the spotlight.",
                "Kumo is this little shadowy creature that sticks with me all the time. Very cute, slightly dramatic, and honestly a bit spoiled.",
                "Kumo is my little companion. It mostly floats around, naps, and silently judges people with me.",
            ]
        )

    if any(phrase in text for phrase in ("what are you doing", "wyd", "what were you doing", "what u doing")):
        return random.choice(
            [
                "A little bit of everything, honestly. I was just switching between Blox Fruits and anime stuff before you pulled me into chat.",
                "I was just hanging out with Kumo and half-thinking about whether I should watch anime or grind a little more in Blox Fruits.",
                "Nothing too wild. Just chilling, keeping Kumo company, and pretending I was about to be productive.",
            ]
        )

    if any(phrase in text for phrase in ("do you sleep", "why don't you sleep", "why dont you sleep", "are you awake", "still awake", "up this late")):
        return random.choice(
            [
                "I do sleep, just at slightly cursed hours. Late-night chats and anime episodes kind of ruin normal schedules.",
                "A little, yes. I'm just more awake when everything gets quiet, so I end up being around late.",
                "I sleep, I swear. Kumo just has terrible timing and somehow I stay up with it.",
            ]
        )

    return None


def get_follow_up_reply(last_topic, user_display_name):
    follow_up_lines = {
        "grinding": [
            f"If you're still on grinding, {user_display_name}, I'd pick comfort over flashy moves every time.",
            "For grinding follow-ups, I'd still lean toward safe farming and easy movement.",
        ],
        "pvp": [
            "If we're still on PvP, strong movement and clean combos usually matter more than raw hype.",
            f"For PvP follow-ups, {user_display_name}, pick something that matches how you like to pressure people.",
        ],
        "trading": [
            "If we're still talking trading, demand is the biggest thing to watch.",
            "For trading follow-ups, I'd always compare how easy a fruit is to move, not just how rare it looks.",
        ],
        "raids": [
            "For raids, staying alive and clearing steadily is usually better than trying to speedrun every room.",
            "If we're still on raids, safe AoE is always a good direction.",
        ],
        "haki": [
            "If you mean haki, it's one of those upgrades that always pays off over time.",
            "For haki follow-ups, I'd definitely keep working on it because it helps everywhere.",
        ],
        "race": [
            "Race follow-ups really depend on whether you want tankiness, mobility, or burst.",
            "If we're still on races, I'd match it to your build instead of chasing whatever sounds strongest online.",
        ],
        "sea_events": [
            "For sea event follow-ups, teamwork matters a lot more than people expect.",
            "If we're still on sea events, I'd build around consistency and survival.",
        ],
        "builds": [
            "For build follow-ups, clean stat focus usually feels best.",
            "If we're still on builds, I wouldn't spread stats too wide unless you have a specific reason.",
        ],
        "leveling": [
            "For leveling follow-ups, faster movement saves so much time over a long grind.",
            "If we're still on leveling, I'd keep the setup simple and efficient.",
        ],
        "anime_general": [
            "Anime is one of those topics where I can keep going for ages, so tell me what kind you like.",
            "There is way too much good anime out there, so your mood kind of decides everything.",
        ],
        "anime_recommendations": [
            "If you want, give me a genre and I can narrow it down better.",
            "Recommendations are way easier when I know your mood. Action, sad, mystery, comfort, whatever.",
        ],
        "anime_action": [
            "If you like action, I can give you either flashy fight anime or something more story heavy.",
            "Action anime depends on whether you want pure hype or something with stronger worldbuilding too.",
        ],
        "anime_emotional": [
            "Emotional anime can ruin your whole evening in the best way.",
            "If we're doing emotional anime, I can absolutely give you more heartbreak options.",
        ],
        "anime_one_piece": [
            "With One Piece, the best part is how attached you get without even noticing.",
            "One Piece is such a long ride, but the payoffs are honestly worth it.",
        ],
        "anime_jjk": [
            "JJK is really fun when you want something fast and intense.",
            "If we're still on JJK, the pacing and fights are a huge part of why people get hooked.",
        ],
        "anime_demon_slayer": [
            "Demon Slayer is such a comfort pick if you want clean visuals and straightforward hype.",
            "The animation does so much work in Demon Slayer, and I mean that in a good way.",
        ],
        "anime_naruto": [
            "Naruto has flaws, but its best moments are still so easy to remember.",
            "If we're still on Naruto, I can talk about peak arcs for a while.",
        ],
    }
    return random.choice(follow_up_lines.get(last_topic, [f"Tell me a little more, {user_display_name}."]))


def get_friend_reply(message_text, user_display_name, user_id=None):
    text = clean_message_text(message_text).lower().strip()

    greeting_words = ("hi", "hello", "hey", "yo", "sup", "good morning", "good night")
    thanks_words = ("thanks", "thank you", "ty", "thx")
    bye_words = ("bye", "goodbye", "see you", "gn", "good night")
    positive_mood_words = ("i'm good", "im good", "good", "fine", "great", "awesome", "okay", "ok", "not bad", "gud", "alr", "alright")
    negative_mood_words = ("bad", "sad", "tired", "upset", "not good", "meh", "stress", "stressed", "low")
    bored_words = ("bored", "nothing", "not much", "just chilling", "just chillin", "chillin", "free rn", "free right now", "nm")
    what_about_you_words = ("wbu", "hbu", "what about you", "and you", "abt u", "abt you", "what abt you", "what abt u")
    how_are_you_words = ("how are you", "how r u", "how you doing", "how's it going", "hru", "hru?")
    if contains_unsafe_topic(text):
        clear_conversation_state(user_id)
        return get_safe_reply(user_display_name)

    story_reply = get_story_reply(text, user_display_name)
    if story_reply:
        clear_conversation_state(user_id)
        return story_reply

    anime_reply, anime_topic = get_anime_reply(text, user_display_name)
    if anime_reply:
        set_last_topic(user_id, anime_topic)
        clear_conversation_state(user_id)
        return anime_reply

    blox_fruits_reply, topic_name = get_blox_fruits_reply(text, user_display_name)
    if blox_fruits_reply:
        set_last_topic(user_id, topic_name)
        clear_conversation_state(user_id)
        return blox_fruits_reply

    follow_up_cues = (
        "what about",
        "tell me more",
        "why",
        "which one",
        "which is better",
        "how so",
        "can you explain",
        "more details",
        "and then",
        "so then",
    )
    if any(cue in text for cue in follow_up_cues):
        last_topic = get_last_topic(user_id)
        if last_topic:
            clear_conversation_state(user_id)
            return get_follow_up_reply(last_topic, user_display_name)

    current_state = get_conversation_state(user_id)

    if contains_any(text, greeting_words):
        set_conversation_state(user_id, "asked_how_are_you")
        return random.choice(
            [
                f"hey {user_display_name}, hru?",
                f"heyy {user_display_name}, whats up?",
                f"hii {user_display_name}, hows it going?",
            ]
        )

    if current_state == "asked_how_are_you":
        if contains_any(text, how_are_you_words):
            return random.choice(
                [
                    "im good, wbu?",
                    "im doing fine, hbu?",
                    "pretty good tbh, wbu?",
                ]
            )

        if contains_any(text, positive_mood_words) or contains_any(text, what_about_you_words):
            set_conversation_state(user_id, "asked_what_doing")
            return random.choice(
                [
                    "thats good. wyd rn?",
                    "nicee, what you up to?",
                    "glad to hear that. wyd?",
                ]
            )

        if contains_any(text, negative_mood_words):
            set_conversation_state(user_id, "asked_what_doing")
            return random.choice(
                [
                    "aw, hope it gets better. wyd rn?",
                    "damn, hope it gets better soon. what you doing?",
                ]
            )

        if contains_any(text, bored_words):
            set_conversation_state(user_id, "casual_follow_up")
            return random.choice(
                [
                    "same tbh. wanna just chat a bit?",
                    "fair enough. we can just talk then.",
                ]
            )

    if current_state == "asked_what_doing":
        if contains_any(text, bored_words):
            set_conversation_state(user_id, "casual_follow_up")
            return random.choice(
                [
                    "fair. we can just chat then.",
                    "same kinda. wanna talk anime or blox fruits?",
                ]
            )

        if text:
            set_conversation_state(user_id, "casual_follow_up")
            return random.choice(
                [
                    "nicee, sounds chill.",
                    "ohh okay, thats nice.",
                    "got you, sounds good.",
                ]
            )

    if current_state == "casual_follow_up":
        if contains_any(text, bored_words):
            return random.choice(
                [
                    "we can keep talking if you want.",
                    "pick a topic, ill roll with it.",
                ]
            )

        if "wbu" in text or "what about you" in text or "and you" in text:
            return random.choice(
                [
                    "just chillin with kumo tbh.",
                    "just hanging around here rn.",
                ]
            )

    if contains_any(text, how_are_you_words):
        set_conversation_state(user_id, "asked_what_doing")
        return random.choice(
            [
                "im good, wbu?",
                "doing fine tbh, hbu?",
                "im alr, what about you?",
            ]
        )

    if any(word in text for word in thanks_words):
        clear_conversation_state(user_id)
        return random.choice(
            [
                "anytimee.",
                "np.",
                "youre good.",
            ]
        )

    if any(word in text for word in bye_words):
        clear_conversation_state(user_id)
        return random.choice(
            [
                "cya.",
                "take caree.",
                "see ya soon.",
            ]
        )

    if any(word in text for word in ("help", "can you help", "what can you do")):
        clear_conversation_state(user_id)
        return random.choice(
            [
                "I can chat with you, help with anime or Blox Fruits, and I also handle the welcome and goodbye stuff here.",
                "Mostly I hang out, talk anime and Blox Fruits, and handle the welcome banners in the server.",
                "I can chat, help with Blox Fruits or anime, and do the welcome and goodbye banner stuff too.",
            ]
        )

    if "who are you" in text:
        clear_conversation_state(user_id)
        return random.choice(
            [
                "indra-chan. anime lover, blox fruits grinder, and part-time kumo babysitter.",
                "indra-chan. i talk, watch anime, and grind way too much.",
                "just indra-chan. me and kumo are vibing here.",
            ]
        )

    if "blox fruits" in text:
        set_last_topic(user_id, "blox_fruits_general")
        clear_conversation_state(user_id)
        return random.choice(
            [
                "blox fruits? say less. grind, pvp, or trading?",
                "nicee. what you working on in blox fruits rn?",
                "ask me about fruits, raids, builds, whatever.",
            ]
        )

    if "?" in text:
        clear_conversation_state(user_id)
        return random.choice(
            [
                "hmm, what do you mean exactly?",
                "wait, which part?",
                "tell me a bit more.",
            ]
        )

    return random.choice(
        [
            "ohh okay.",
            "hmm, go on.",
            "im listening.",
            "tell me moree.",
        ]
    )


async def is_reply_to_bot(message):
    if bot.user is None or message.reference is None:
        return False

    resolved = message.reference.resolved
    if isinstance(resolved, discord.Message):
        return resolved.author.id == bot.user.id

    if message.reference.message_id is None:
        return False

    try:
        referenced_message = await message.channel.fetch_message(message.reference.message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return False

    return referenced_message.author.id == bot.user.id


def load_font(font_path, size):
    fallback_fonts = [
        font_path,
        BASE_DIR / "assets" / "fonts" / "helvetica.ttf",
        BASE_DIR / "assets" / "fonts" / "helvetica_bold.ttf",
        Path("C:/Windows/Fonts/Helvetica.ttf"),
        Path("C:/Windows/Fonts/HelveticaNeue.ttf"),
        Path("C:/Windows/Fonts/bahnschrift.ttf"),
        Path("C:/Windows/Fonts/trebuc.ttf"),
        Path("C:/Windows/Fonts/calibri.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
    ]

    for candidate in fallback_fonts:
        if candidate and candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size=size)
            except OSError:
                pass

    return ImageFont.load_default()


def load_display_font(font_path, size):
    fallback_fonts = [
        font_path,
        BASE_DIR / "assets" / "fonts" / "helvetica_bold.ttf",
        BASE_DIR / "assets" / "fonts" / "helvetica.ttf",
        Path("C:/Windows/Fonts/Helvetica-Bold.ttf"),
        Path("C:/Windows/Fonts/Helvetica.ttf"),
        Path("C:/Windows/Fonts/HelveticaNeue.ttf"),
        Path("C:/Windows/Fonts/bahnschrift.ttf"),
        Path("C:/Windows/Fonts/trebucbd.ttf"),
        Path("C:/Windows/Fonts/framd.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
    ]

    for candidate in fallback_fonts:
        if candidate and candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size=size)
            except OSError:
                pass

    return ImageFont.load_default()


def load_font_from_candidates(candidates, size):
    for candidate in candidates:
        if candidate and candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size=size)
            except OSError:
                pass

    return ImageFont.load_default()


def load_banner_font(style, size):
    font_styles = {
        "heading": [
            FONT_BOLD,
            BASE_DIR / "assets" / "fonts" / "muse_display.ttf",
            BASE_DIR / "assets" / "fonts" / "muse.ttf",
            Path("C:/Windows/Fonts/georgiab.ttf"),
            Path("C:/Windows/Fonts/cambriab.ttf"),
            Path("C:/Windows/Fonts/timesbd.ttf"),
        ],
        "badge": [
            FONT_BOLD,
            FONT_REGULAR,
            Path("C:/Windows/Fonts/georgiab.ttf"),
            Path("C:/Windows/Fonts/cambriab.ttf"),
            Path("C:/Windows/Fonts/timesbd.ttf"),
        ],
        "connector": [
            FONT_ITALIC,
            FONT_REGULAR,
            Path("C:/Windows/Fonts/georgiai.ttf"),
            Path("C:/Windows/Fonts/cambriai.ttf"),
            Path("C:/Windows/Fonts/timesi.ttf"),
        ],
        "server": [
            FONT_REGULAR,
            FONT_LIGHT,
            Path("C:/Windows/Fonts/georgia.ttf"),
            Path("C:/Windows/Fonts/cambria.ttc"),
            Path("C:/Windows/Fonts/times.ttf"),
        ],
    }

    return load_font_from_candidates(font_styles.get(style, [FONT_REGULAR]), size)


def fit_text(draw, text, font, max_width):
    if not text:
        return ""

    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    if width <= max_width:
        return text

    trimmed = text
    while len(trimmed) > 1:
        trimmed = trimmed[:-1]
        candidate = trimmed + "..."
        box = draw.textbbox((0, 0), candidate, font=font)
        width = box[2] - box[0]
        if width <= max_width:
            return candidate

    return text


def lerp_color(start_color, end_color, amount):
    return tuple(
        int(start_color[index] + (end_color[index] - start_color[index]) * amount)
        for index in range(3)
    )


def draw_glow_text(canvas, text, position, font, fill, glow_color, stroke_color):
    glow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    glow_draw.text(position, text, font=font, fill=glow_color, anchor="mm")
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(12))
    canvas.alpha_composite(glow_layer)

    draw = ImageDraw.Draw(canvas)
    draw.text(
        position,
        text,
        font=font,
        fill=(0, 0, 0, 160),
        anchor="mm",
        stroke_width=2,
        stroke_fill=(0, 0, 0, 160),
    )
    draw.text(
        position,
        text,
        font=font,
        fill=fill,
        anchor="mm",
        stroke_width=2,
        stroke_fill=stroke_color,
    )


def wave(progress, phase=0.0):
    return (math.sin((progress + phase) * math.tau) + 1.0) / 2.0


def apply_banner_background_effects(background, progress=0.0):
    effects = Image.new("RGBA", (BANNER_WIDTH, BANNER_HEIGHT), (0, 0, 0, 0))
    fx = ImageDraw.Draw(effects)

    left_shift = int((wave(progress, 0.0) - 0.5) * 34)
    right_shift = int((wave(progress, 0.35) - 0.5) * 30)
    left_alpha = 218 + int(wave(progress, 0.15) * 28)
    right_alpha = 208 + int(wave(progress, 0.52) * 32)

    # Offset accent plates behind the main card with a subtle float.
    fx.rounded_rectangle((58 + left_shift, 46, 560 + left_shift, 360), radius=88, fill=(246, 164, 223, left_alpha))
    fx.rounded_rectangle((750 + right_shift, 398, 1216 + right_shift, 690), radius=78, fill=(196, 152, 255, right_alpha))

    # Ambient glows stay soft and move just enough to feel alive.
    glow_x = int((wave(progress, 0.22) - 0.5) * 44)
    glow_y = int((wave(progress, 0.64) - 0.5) * 28)
    fx.ellipse((-20 + glow_x, 26 + glow_y, 480 + glow_x, 440 + glow_y), fill=(255, 178, 231, 42 + int(wave(progress, 0.18) * 14)))
    fx.ellipse((730 - glow_x, 330 - glow_y, 1300 - glow_x, 760 - glow_y), fill=(198, 156, 255, 46 + int(wave(progress, 0.5) * 16)))
    fx.ellipse((340, 86, 980, 560), fill=(255, 255, 255, 10 + int(wave(progress, 0.72) * 8)))

    shimmer_offset = int((wave(progress, 0.05) - 0.5) * 70)
    fx.rounded_rectangle((150 + shimmer_offset, 82, 420 + shimmer_offset, 128), radius=24, fill=(255, 255, 255, 10))
    fx.rounded_rectangle((836 - shimmer_offset, 500, 1134 - shimmer_offset, 544), radius=24, fill=(255, 255, 255, 9))

    # Soft vignette and subtle texture.
    fx.rectangle((0, 0, BANNER_WIDTH, BANNER_HEIGHT), fill=(0, 0, 0, 34))
    sparkle_alpha = 54 + int(wave(progress, 0.3) * 24)
    for x_pos, y_pos, radius in ((138, 110, 5), (252, 76, 4), (986, 496, 5), (1086, 594, 4)):
        fx.ellipse(
            (x_pos - radius, y_pos - radius, x_pos + radius, y_pos + radius),
            fill=(255, 255, 255, sparkle_alpha),
        )

    effects = effects.filter(ImageFilter.GaussianBlur(7))
    background.alpha_composite(effects)

    accent_layer = Image.new("RGBA", (BANNER_WIDTH, BANNER_HEIGHT), (0, 0, 0, 0))
    accent_draw = ImageDraw.Draw(accent_layer)
    accent_draw.rounded_rectangle((66 + left_shift, 54, 552 + left_shift, 350), radius=88, fill=(248, 165, 224, 255))
    accent_draw.rounded_rectangle((762 + right_shift, 410, 1208 + right_shift, 682), radius=76, fill=(197, 154, 255, 252))
    accent_layer = accent_layer.filter(ImageFilter.GaussianBlur(2))
    background.alpha_composite(accent_layer)


def build_default_background(progress=0.0):
    background = Image.new("RGBA", (BANNER_WIDTH, BANNER_HEIGHT), (12, 12, 15, 255))
    draw = ImageDraw.Draw(background)

    top_color = (8, 8, 10)
    middle_color = (18, 18, 22)
    bottom_color = (10, 10, 14)

    for y_pos in range(BANNER_HEIGHT):
        blend = y_pos / max(BANNER_HEIGHT - 1, 1)
        if blend < 0.52:
            local_blend = blend / 0.52
            color = lerp_color(top_color, middle_color, local_blend)
        else:
            local_blend = (blend - 0.52) / 0.48
            color = lerp_color(middle_color, bottom_color, local_blend)
        draw.line((0, y_pos, BANNER_WIDTH, y_pos), fill=color + (255,))

    apply_banner_background_effects(background, progress)
    return background


def load_background(progress=0.0):
    if BACKGROUND_IMAGE and Path(BACKGROUND_IMAGE).exists() and Path(BACKGROUND_IMAGE).suffix.lower() != ".gif":
        image = Image.open(BACKGROUND_IMAGE).convert("RGBA")
        background = ImageOps.fit(image, (BANNER_WIDTH, BANNER_HEIGHT), method=RESAMPLE)
        shade = Image.new("RGBA", (BANNER_WIDTH, BANNER_HEIGHT), (0, 0, 0, 84))
        background.alpha_composite(shade)
        apply_banner_background_effects(background, progress)
        return background
    return build_default_background(progress)


def get_animated_background_path(banner_kind="welcome"):
    preferred_gif = GOODBYE_BACKGROUND_GIF if banner_kind == "goodbye" else WELCOME_BACKGROUND_GIF
    if preferred_gif and Path(preferred_gif).exists():
        return Path(preferred_gif)

    if banner_kind == "goodbye" and WELCOME_BACKGROUND_GIF and Path(WELCOME_BACKGROUND_GIF).exists():
        return Path(WELCOME_BACKGROUND_GIF)

    if BACKGROUND_IMAGE and Path(BACKGROUND_IMAGE).exists() and Path(BACKGROUND_IMAGE).suffix.lower() == ".gif":
        return Path(BACKGROUND_IMAGE)

    if BACKGROUND_DIR.exists():
        for candidate in sorted(BACKGROUND_DIR.iterdir()):
            if candidate.is_file() and candidate.suffix.lower() == ".gif":
                return candidate

    return None


def get_banner_output_extension(banner_kind="welcome"):
    return ".gif" if get_animated_background_path(banner_kind) else ".gif"


def load_gif_background_frame(frame):
    image = frame.convert("RGBA")
    image = ImageOps.fit(image, (BANNER_WIDTH, BANNER_HEIGHT), method=RESAMPLE)
    # The source GIF is smaller than the final banner, so a light sharpen helps it
    # stay clearer after upscaling without making it look harsh.
    return image.filter(ImageFilter.UnsharpMask(radius=1.4, percent=115, threshold=3))


def save_animated_member_banner(
    *,
    gif_path,
    title_text,
    username,
    server_line,
    badge_text,
    avatar_bytes,
    output_path,
):
    frames = []
    durations = []
    palette_mode = Image.Palette.ADAPTIVE if hasattr(Image, "Palette") else Image.ADAPTIVE

    with Image.open(gif_path) as gif:
        total_frames = getattr(gif, "n_frames", 1)
        if total_frames <= FULL_FRAME_GIF_LIMIT:
            frame_step = 1
            selected_indexes = list(range(total_frames))
        else:
            frame_step = max(1, total_frames // MAX_GIF_FRAMES)
            selected_indexes = list(range(0, total_frames, frame_step))[:MAX_GIF_FRAMES]

        for frame_index in selected_indexes:
            gif.seek(frame_index)
            duration = max(GIF_FRAME_MIN_DURATION_MS, int(gif.info.get("duration", 80)) * frame_step)
            canvas = load_gif_background_frame(gif)
            draw_member_banner_content(canvas, title_text, username, server_line, badge_text, avatar_bytes)
            frames.append(canvas.convert("P", palette=palette_mode, colors=GIF_COLOR_COUNT))
            durations.append(duration)

    if not frames:
        raise ValueError("The GIF background has no frames.")

    frames[0].save(
        output_path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        disposal=2,
        optimize=True,
    )


def save_generated_member_banner(
    *,
    title_text,
    username,
    server_line,
    badge_text,
    avatar_bytes,
    output_path,
):
    frames = []
    durations = []
    palette_mode = Image.Palette.ADAPTIVE if hasattr(Image, "Palette") else Image.ADAPTIVE

    for frame_index in range(DEFAULT_ANIMATED_FRAME_COUNT):
        progress = frame_index / DEFAULT_ANIMATED_FRAME_COUNT
        canvas = load_background(progress)
        draw_member_banner_content(canvas, title_text, username, server_line, badge_text, avatar_bytes)
        frames.append(canvas.convert("P", palette=palette_mode, colors=GIF_COLOR_COUNT))
        durations.append(DEFAULT_ANIMATED_FRAME_DURATION_MS)

    frames[0].save(
        output_path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        disposal=2,
        optimize=True,
    )


def draw_member_banner_content(canvas, title_text, username, server_line, badge_text, avatar_bytes):
    draw_outer_glow(canvas)
    card_left, card_top, card_right, card_bottom = draw_info_card(canvas)

    avatar_image = create_avatar_image(avatar_bytes)
    avatar_image = avatar_image.resize((210, 210), RESAMPLE)
    avatar_x = (canvas.width - avatar_image.width) // 2
    avatar_y = card_top + 118
    canvas.alpha_composite(avatar_image, (avatar_x, avatar_y))

    title_font = load_banner_font("heading", 68)
    connector_font = load_banner_font("connector", 42)
    info_font = load_banner_font("server", 42)
    count_font = load_banner_font("badge", 37)

    text_left = card_left + 120
    text_right = card_right - 120
    text_center_x = (text_left + text_right) // 2

    draw = ImageDraw.Draw(canvas)
    heading_text = fit_text(draw, f"{title_text.title()} {username}", title_font, text_right - text_left)
    connector_text = "to" if title_text.upper() == "WELCOME" else "from"
    safe_server_name = fit_text(draw, server_line, info_font, text_right - text_left)
    safe_badge_text = fit_text(draw, badge_text, count_font, 560)

    draw_member_badge(canvas, safe_badge_text, count_font, (text_center_x, card_top + 64))

    draw_glow_text(
        canvas,
        heading_text,
        (text_center_x, card_top + 390),
        title_font,
        fill=(250, 252, 255, 255),
        glow_color=(234, 203, 255, 108),
        stroke_color=(34, 34, 36, 255),
    )
    draw_glow_text(
        canvas,
        connector_text,
        (text_center_x, card_top + 462),
        connector_font,
        fill=(242, 224, 255, 255),
        glow_color=(233, 197, 255, 72),
        stroke_color=(36, 36, 38, 255),
    )
    draw_glow_text(
        canvas,
        safe_server_name,
        (text_center_x, card_top + 532),
        info_font,
        fill=(252, 252, 252, 255),
        glow_color=(214, 180, 255, 70),
        stroke_color=(34, 34, 36, 255),
    )


def create_avatar_image(avatar_bytes):
    avatar = Image.open(BytesIO(avatar_bytes)).convert("RGBA")
    avatar = ImageOps.fit(avatar, (AVATAR_SIZE, AVATAR_SIZE), method=RESAMPLE)

    mask = Image.new("L", (AVATAR_SIZE, AVATAR_SIZE), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.ellipse((0, 0, AVATAR_SIZE - 1, AVATAR_SIZE - 1), fill=255)
    avatar.putalpha(mask)

    border_padding = 12
    frame_size = AVATAR_SIZE + border_padding * 2
    framed_avatar = Image.new("RGBA", (frame_size + 20, frame_size + 20), (0, 0, 0, 0))

    shadow = Image.new("RGBA", framed_avatar.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.ellipse((10, 10, frame_size + 10, frame_size + 10), fill=(214, 167, 255, 115))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    framed_avatar.alpha_composite(shadow)

    border = Image.new("RGBA", framed_avatar.size, (0, 0, 0, 0))
    border_draw = ImageDraw.Draw(border)
    border_draw.ellipse(
        (10, 10, frame_size + 10, frame_size + 10),
        fill=(250, 250, 252, 255),
    )
    border_draw.ellipse(
        (16, 16, frame_size + 4, frame_size + 4),
        fill=(255, 255, 255, 0),
        outline=(238, 198, 255, 150),
        width=2,
    )

    framed_avatar.alpha_composite(border)
    framed_avatar.alpha_composite(avatar, (20, 20))
    return framed_avatar


def draw_info_card(canvas):
    card_bounds = (104, 78, canvas.width - 104, canvas.height - 62)
    left, top, right, bottom = card_bounds

    card = Image.new("RGBA", canvas.size, (0, 0, 0, 0))

    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (left + 4, top + 10, right + 12, bottom + 10),
        radius=76,
        fill=(0, 0, 0, 82),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    card.alpha_composite(shadow)

    glass = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    glass_draw = ImageDraw.Draw(glass)
    glass_draw.rounded_rectangle(
        card_bounds,
        radius=76,
        fill=(24, 24, 30, 122),
    )
    glass_draw.rounded_rectangle(
        (left, top, right, top + 156),
        radius=76,
        fill=(255, 255, 255, 18),
    )
    glass = glass.filter(ImageFilter.GaussianBlur(2))
    card.alpha_composite(glass)

    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle(
        card_bounds,
        radius=76,
        outline=(220, 236, 255, 56),
        width=2,
    )
    draw.rounded_rectangle(
        (left + 14, top + 14, right - 14, bottom - 14),
        radius=64,
        outline=(255, 255, 255, 20),
        width=1,
    )

    canvas.alpha_composite(card)
    return card_bounds


def draw_outer_glow(canvas):
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    draw.rounded_rectangle(
        (44, 42, canvas.width - 44, canvas.height - 42),
        radius=48,
        outline=(255, 255, 255, 18),
        width=1,
    )

    glow = overlay.filter(ImageFilter.GaussianBlur(6))
    canvas.alpha_composite(glow)
    canvas.alpha_composite(overlay)


def draw_member_badge(canvas, text, font, center):
    temp_draw = ImageDraw.Draw(canvas)
    box = temp_draw.textbbox((0, 0), text, font=font)
    text_width = box[2] - box[0]
    text_height = box[3] - box[1]

    padding_x = 48
    padding_y = 22
    left = center[0] - (text_width // 2) - padding_x
    top = center[1] - (text_height // 2) - padding_y
    right = center[0] + (text_width // 2) + padding_x
    bottom = center[1] + (text_height // 2) + padding_y

    badge = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(badge)
    draw.rounded_rectangle(
        (left, top, right, bottom),
        radius=28,
        fill=(36, 38, 46, 150),
        outline=(255, 255, 255, 34),
        width=1,
    )
    badge = badge.filter(ImageFilter.GaussianBlur(0.5))
    canvas.alpha_composite(badge)

    draw_glow_text(
        canvas,
        text,
        center,
        font,
        fill=(255, 255, 255, 255),
        glow_color=(230, 197, 255, 120),
        stroke_color=(44, 44, 44, 255),
    )


def draw_header_divider(canvas, text_center_x):
    return None


def create_member_banner(title_text, username, server_line, badge_text, avatar_bytes, output_path, banner_kind="welcome"):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    animated_background = get_animated_background_path(banner_kind)

    if animated_background:
        save_animated_member_banner(
            gif_path=animated_background,
            title_text=title_text,
            username=username,
            server_line=server_line,
            badge_text=badge_text,
            avatar_bytes=avatar_bytes,
            output_path=output_path,
        )
        return output_path

    save_generated_member_banner(
        title_text=title_text,
        username=username,
        server_line=server_line,
        badge_text=badge_text,
        avatar_bytes=avatar_bytes,
        output_path=output_path,
    )
    return output_path


async def get_or_create_text_channel(guild, channel_name, channel_id=None, reason=None):
    if channel_id is not None:
        channel = guild.get_channel(channel_id)
        if isinstance(channel, discord.TextChannel):
            return channel
        logger.warning("Channel ID %s was not found in '%s'. Falling back to channel name.", channel_id, guild.name)

    for channel in guild.text_channels:
        if channel.name.lower() == channel_name.lower():
            return channel

    try:
        created_channel = await guild.create_text_channel(
            name=channel_name,
            reason=reason or f"Auto-created #{channel_name} for the welcome bot.",
        )
        logger.info("Created channel '%s' in '%s'.", created_channel.name, guild.name)
        return created_channel
    except discord.Forbidden:
        logger.error("I do not have permission to create #%s in '%s'.", channel_name, guild.name)
    except discord.HTTPException as error:
        logger.error("Could not create #%s in '%s': %s", channel_name, guild.name, error)

    return None


async def get_welcome_channel(guild):
    return await get_or_create_text_channel(
        guild,
        WELCOME_CHANNEL_NAME,
        WELCOME_CHANNEL_ID,
        "Auto-created welcome channel for member join messages.",
    )


async def get_goodbye_channel(guild):
    return await get_or_create_text_channel(
        guild,
        GOODBYE_CHANNEL_NAME,
        GOODBYE_CHANNEL_ID,
        "Auto-created goodbye channel for member leave messages.",
    )


async def send_member_banner(channel, member, message_text, title_text, badge_text, server_line=None, banner_kind="welcome"):
    TEMP_DIR.mkdir(exist_ok=True)
    output_extension = get_banner_output_extension(banner_kind)
    output_file = TEMP_DIR / f"member_event_{member.guild.id}_{member.id}{output_extension}"

    try:
        avatar_asset = member.display_avatar.replace(format="png", size=256)
        avatar_bytes = await avatar_asset.read()

        create_member_banner(
            title_text=title_text,
            username=member.display_name,
            server_line=server_line or member.guild.name,
            badge_text=badge_text,
            avatar_bytes=avatar_bytes,
            output_path=output_file,
            banner_kind=banner_kind,
        )

        banner_file = discord.File(str(output_file), filename=f"member-banner{output_extension}")
        await channel.send(content=message_text, file=banner_file)
        logger.info("Sent member banner for '%s' in '%s'.", member, member.guild.name)
    except Exception as error:
        logger.exception("Failed to send member banner for '%s': %s", member, error)
        await channel.send(message_text)
    finally:
        if output_file.exists():
            try:
                output_file.unlink()
            except OSError as error:
                logger.warning("Could not delete temporary file '%s': %s", output_file, error)


async def send_test_welcome(channel, member):
    member_count = member.guild.member_count or len(member.guild.members)
    server_name = member.guild.name
    welcome_text = (
        f"Welcome {member.mention} to {server_name}, "
        f"you are the {ordinal(member_count)} member! {WAVING_HAND}"
    )
    await send_member_banner(
        channel=channel,
        member=member,
        message_text=welcome_text,
        title_text="WELCOME",
        badge_text=f"Member #{member_count}",
        server_line=server_name,
        banner_kind="welcome",
    )


async def send_test_goodbye(channel, member):
    member_count = member.guild.member_count or len(member.guild.members)
    server_name = member.guild.name
    goodbye_text = (
        f"{member.display_name} has left {server_name}. "
        f"We are now {member_count} members. {BROKEN_HEART}"
    )
    await send_member_banner(
        channel=channel,
        member=member,
        message_text=goodbye_text,
        title_text="GOODBYE",
        badge_text=f"Now {member_count} Members",
        server_line=server_name,
        banner_kind="goodbye",
    )


def is_command_admin(user):
    return user is not None and user.id == COMMAND_ADMIN_USER_ID


intents = discord.Intents.default()
intents.members = True
intents.guilds = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.slash_command(name="welcome", description="Send a test welcome banner.")
async def welcome_slash_command(
    ctx,
    member: discord.Option(discord.Member, "Pick a member to test the banner for", required=False) = None,
):
    if ctx.guild is None or ctx.channel is None:
        await ctx.respond("This command can only be used inside a server.", ephemeral=True)
        return

    if not is_command_admin(ctx.author):
        await ctx.respond("Only the bot admin can use this command.", ephemeral=True)
        return

    target_member = member or ctx.author
    await ctx.defer(ephemeral=True)
    welcome_channel = await get_welcome_channel(ctx.guild)
    if welcome_channel is None:
        await ctx.followup.send("I could not find or create the welcome channel.", ephemeral=True)
        return

    await send_test_welcome(welcome_channel, target_member)
    await ctx.followup.send(f"Test welcome banner sent in #{welcome_channel.name}.", ephemeral=True)


@bot.command(name="welcome")
async def welcome_prefix_command(ctx, member: discord.Member = None):
    if ctx.guild is None:
        return

    if not is_command_admin(ctx.author):
        await ctx.reply("Only the bot admin can use this command.", mention_author=False)
        return

    target_member = member or ctx.author
    welcome_channel = await get_welcome_channel(ctx.guild)
    if welcome_channel is None:
        await ctx.reply("I could not find or create the welcome channel.", mention_author=False)
        return

    await send_test_welcome(welcome_channel, target_member)


@bot.slash_command(name="goodbye", description="Send a test goodbye banner.")
async def goodbye_slash_command(
    ctx,
    member: discord.Option(discord.Member, "Pick a member to test the banner for", required=False) = None,
):
    if ctx.guild is None or ctx.channel is None:
        await ctx.respond("This command can only be used inside a server.", ephemeral=True)
        return

    if not is_command_admin(ctx.author):
        await ctx.respond("Only the bot admin can use this command.", ephemeral=True)
        return

    target_member = member or ctx.author
    await ctx.defer(ephemeral=True)
    goodbye_channel = await get_goodbye_channel(ctx.guild)
    if goodbye_channel is None:
        await ctx.followup.send("I could not find or create the goodbye channel.", ephemeral=True)
        return

    await send_test_goodbye(goodbye_channel, target_member)
    await ctx.followup.send(f"Test goodbye banner sent in #{goodbye_channel.name}.", ephemeral=True)


@bot.command(name="goodbye")
async def goodbye_prefix_command(ctx, member: discord.Member = None):
    if ctx.guild is None:
        return

    if not is_command_admin(ctx.author):
        await ctx.reply("Only the bot admin can use this command.", mention_author=False)
        return

    target_member = member or ctx.author
    goodbye_channel = await get_goodbye_channel(ctx.guild)
    if goodbye_channel is None:
        await ctx.reply("I could not find or create the goodbye channel.", mention_author=False)
        return

    await send_test_goodbye(goodbye_channel, target_member)


@bot.event
async def on_ready():
    global COMMANDS_SYNCED

    if bot.user:
        logger.info("Logged in as %s (%s)", bot.user, bot.user.id)

    if not COMMANDS_SYNCED:
        try:
            await bot.sync_commands()
            COMMANDS_SYNCED = True
            logger.info("Slash commands synced.")
        except Exception as error:
            logger.warning("Could not sync slash commands: %s", error)

    for guild in bot.guilds:
        await get_welcome_channel(guild)
        await get_goodbye_channel(guild)


@bot.event
async def on_guild_join(guild):
    await get_welcome_channel(guild)
    await get_goodbye_channel(guild)
    logger.info("Prepared welcome/goodbye channels in '%s'.", guild.name)


@bot.event
async def on_member_join(member):
    channel = await get_welcome_channel(member.guild)
    if channel is None:
        return

    await send_test_welcome(channel, member)


@bot.event
async def on_member_remove(member):
    channel = await get_goodbye_channel(member.guild)
    if channel is None:
        return

    await send_test_goodbye(channel, member)


@bot.event
async def on_message(message):
    if message.author.bot:
        return

    if message.guild is not None and is_general_chat_channel(message.channel):
        bot_mentioned = bot.user is not None and bot.user in message.mentions
        replied_to_bot = await is_reply_to_bot(message)
        if bot_mentioned or replied_to_bot:
            conversation_key = get_ai_conversation_key(message)
            async with message.channel.typing():
                await asyncio.sleep(random.uniform(1.0, 3.0))
                reply_text = await asyncio.to_thread(
                    generate_ai_reply,
                    message.content.strip(),
                    message.author.display_name,
                    message.author.id,
                    conversation_key,
                    message.guild.name,
                )

            await message.reply(reply_text, mention_author=False)

    await bot.process_commands(message)


def main():
    global OPENAI_CLIENT

    welcome_gif_background = get_animated_background_path("welcome")
    goodbye_gif_background = get_animated_background_path("goodbye")

    print("Discord Welcome Bot")
    print("Server name: automatic per Discord server")
    print(f"Welcome channel: #{WELCOME_CHANNEL_NAME}")
    print(f"Goodbye channel: #{GOODBYE_CHANNEL_NAME}")
    print(f"General chat channel: #{GENERAL_CHAT_CHANNEL_NAME}")
    print(f"AI model: {OPENAI_MODEL}")
    if welcome_gif_background:
        print(f"Welcome GIF background: ON ({welcome_gif_background.name})")
    else:
        print("Welcome GIF background: ON (built-in animated background)")
    if goodbye_gif_background:
        print(f"Goodbye GIF background: ON ({goodbye_gif_background.name})")
    else:
        print("Goodbye GIF background: ON (built-in animated background)")

    print("Paste your OpenAI API key below to enable smart AI chat.")
    print("If you leave it blank, the bot will use local fallback replies only.")
    openai_api_key = input("OpenAI API key (optional): ").strip()

    if openai_api_key:
        if OpenAI is None:
            logger.warning("OpenAI package is not installed. Run: python -m pip install -r requirements.txt")
            print("OpenAI package is missing, so AI chat is disabled for now.")
        else:
            OPENAI_CLIENT = OpenAI(api_key=openai_api_key)
            print("OpenAI chat enabled.")
    else:
        print("OpenAI key skipped. Using local friend-chat mode.")

    print("Paste your Discord bot token below and press Enter.")
    token = input("Discord bot token: ").strip()

    if not token:
        raise ValueError("Bot token cannot be empty.")

    bot.run(token)


if __name__ == "__main__":
    main()
