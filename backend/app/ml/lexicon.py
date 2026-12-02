"""Loads the YAML resources (aspect ontology + opinion lexicon) once, normalising every key with
the same tokenizer the analysis uses so spelling variants and Unicode forms line up."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.ml.text import tokenize

RESOURCE_DIR = Path(__file__).resolve().parent / "resources"

STOPWORDS = set("""
a an the is are was were be been being am it its it's this that these those i me my mine you your he she his her we
our they their them what which who whom why how when where have has had do does did done will would can could should
may might must shall there here because while until though and but or if then than with without for of to in on at by
from about after before during into over under again also just only so too very really quite pretty much many more
most less some any all every each other same such own get got make made go going went come came take took see seen
know think want need like even still ever already yet one two three first last thing things stuff lot lots way bit
hai hain ho hota hoti hote tha thi the ka ki ke ko se me mein mai main par pe bhi aur ya to toh ye yeh yah wo woh vo
kya kyun kaise kaisa kaisi kitna kitni kab kahan kaun koi kuch sab sabhi bahut thoda zyada kam abhi phir fir bas sirf
mera meri mere tera teri tere apna apni apne uska uski uske iska iski iske isme usme hum tum aap unka unki unke hamara
mujhe hume wala wali wale liya liye lena diya dena kar karna karta karti karte kiya raha rahi rahe gaya gayi hua hui
hue jab tab agar lekin magar kyunki isliye na nahi mat haan ji yaar bhai bro dude guys sir bhaiya dost log logo
phone mobile product device video review channel content model unit version everything nothing something anything
people person time year years month months day days week weeks hour hours minute minutes today now please thanks
thank thx pls plz brother sister friend friends love subscribe subscribed comment comments like likes watch watching
also yes no ok okay new old use used using buy bought buying price
honestly actually literally basically definitely probably overall anyway though however still
experience opinion review reviewer thanks great good bad nice best worst issue issues problem problems
ngl tbh imo imho btw lol sach matlab
है हैं हो था थी थे का की के को से में पर भी और या तो ये यह वो क्या कैसे कैसा कैसी कितना कोई कुछ सब बहुत थोड़ा
""".split())


@dataclass(frozen=True)
class AspectDef:
    name: str
    display: str
    display_hi: str
    terms: tuple[tuple[str, ...], ...]
    implicit: tuple[tuple[str, ...], ...] = ()
    problems: tuple[tuple[str, ...], ...] = ()
    origin: str = "ontology"


@dataclass(frozen=True)
class CategoryDef:
    name: str
    strong: tuple[tuple[str, ...], ...]
    weak: tuple[tuple[str, ...], ...]
    aspects: tuple[str, ...]


@dataclass
class OpinionLexicon:
    words: dict[str, float] = field(default_factory=dict)
    phrases: dict[tuple[str, ...], float] = field(default_factory=dict)
    negators_pre: set[str] = field(default_factory=set)
    negators_post: set[tuple[str, ...]] = field(default_factory=set)
    intensifiers: dict[str, float] = field(default_factory=dict)
    diminishers: dict[tuple[str, ...], float] = field(default_factory=dict)
    quantity_low: set[tuple[str, ...]] = field(default_factory=set)
    quantity_high: set[str] = field(default_factory=set)
    contextual: dict[str, dict[str, float]] = field(default_factory=dict)
    question_words: set[str] = field(default_factory=set)
    pronouns: set[str] = field(default_factory=set)
    coordinators: set[str] = field(default_factory=set)
    max_phrase_len: int = 1

    def is_opinion_token(self, tok: str) -> bool:
        return tok in self.words or tok in self.contextual


def _tok_tuple(term: Any) -> tuple[str, ...]:
    return tuple(tokenize(str(term)))


def _tuples(items: list[Any] | None) -> tuple[tuple[str, ...], ...]:
    out = []
    for item in items or []:
        t = _tok_tuple(item)
        if t and t not in out:
            out.append(t)
    return tuple(out)


@lru_cache(maxsize=1)
def load_ontology() -> tuple[dict[str, AspectDef], dict[str, CategoryDef], tuple[str, ...]]:
    with (RESOURCE_DIR / "aspects.yaml").open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    aspects: dict[str, AspectDef] = {}
    for name, spec in data["aspects"].items():
        aspects[name] = AspectDef(
            name=name,
            display=spec.get("display", name.replace("_", " ").title()),
            display_hi=spec.get("display_hi", spec.get("display", name)),
            terms=_tuples(spec.get("terms")),
            implicit=_tuples(spec.get("implicit")),
            problems=_tuples(spec.get("problems")),
        )
    categories: dict[str, CategoryDef] = {}
    for name, spec in data["categories"].items():
        ind = spec.get("indicators") or {}
        missing = [a for a in spec.get("aspects", []) if a not in aspects]
        if missing:
            raise ValueError(f"category {name} references unknown aspects {missing}")
        categories[name] = CategoryDef(name, _tuples(ind.get("strong")), _tuples(ind.get("weak")),
                                       tuple(spec.get("aspects", [])))
    return aspects, categories, tuple(data.get("generic_aspects", []))


@lru_cache(maxsize=1)
def load_opinion_lexicon() -> OpinionLexicon:
    with (RESOURCE_DIR / "sentiment.yaml").open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    lex = OpinionLexicon()
    for word, score in data["words"].items():
        toks = _tok_tuple(word)
        if len(toks) == 1:
            lex.words[toks[0]] = float(score)
        elif toks:
            lex.phrases[toks] = float(score)
    for phrase, score in data["phrases"].items():
        toks = _tok_tuple(phrase)
        if toks:
            lex.phrases[toks] = float(score)
    for neg in data["negators_pre"]:
        toks = _tok_tuple(neg)
        if len(toks) == 1:
            lex.negators_pre.add(toks[0])
        # "n't" contractions tokenise as part of the word ("don't"), handled via the list
    lex.negators_post = {t for t in (_tok_tuple(n) for n in data["negators_post"]) if t}
    lex.intensifiers = {_tok_tuple(k)[0]: float(v) for k, v in data["intensifiers"].items() if _tok_tuple(k)}
    lex.diminishers = {t: float(v) for k, v in data["diminishers"].items() if (t := _tok_tuple(k))}
    lex.quantity_low = {t for t in (_tok_tuple(w) for w in data["quantity_low"]) if t}
    lex.quantity_high = {t[0] for t in (_tok_tuple(w) for w in data["quantity_high"]) if len(t) == 1}
    for word, mapping in data["contextual"].items():
        toks = _tok_tuple(word)
        if toks:
            lex.contextual[toks[0]] = {k: float(v) for k, v in mapping.items()}
    lex.question_words = {t[0] for t in (_tok_tuple(w) for w in data["question_words"]) if t}
    lex.pronouns = {t[0] for t in (_tok_tuple(w) for w in data["pronouns"]) if t}
    lex.coordinators = {t[0] for t in (_tok_tuple(w) for w in data["coordinators"]) if t} | {",", "&", "+"}
    lex.max_phrase_len = max([len(p) for p in lex.phrases] + [1])
    return lex
