"""The eighteen chapters: a fixed table, not generated (docs/content_spec.md section 2.3)."""

from typing import NamedTuple


class Chapter(NamedTuple):
    number: int
    verses: int
    name: str
    meaning: str


CHAPTERS: tuple[Chapter, ...] = (
    Chapter(1, 47, "Arjuna Viṣāda Yoga", "Arjuna's dilemma"),
    Chapter(2, 72, "Sāṅkhya Yoga", "Transcendental knowledge"),
    Chapter(3, 43, "Karma Yoga", "The path of selfless action"),
    Chapter(4, 42, "Jñāna Karma Sannyāsa Yoga", "Knowledge and the disciplines of action"),
    Chapter(5, 29, "Karma Sannyāsa Yoga", "The path of renunciation"),
    Chapter(6, 47, "Dhyāna Yoga", "The path of meditation"),
    Chapter(7, 30, "Jñāna Vijñāna Yoga", "Self-knowledge and realization"),
    Chapter(8, 28, "Akṣara Brahma Yoga", "The imperishable absolute"),
    Chapter(9, 34, "Rāja Vidyā Yoga", "The royal knowledge"),
    Chapter(10, 42, "Vibhūti Yoga", "Divine glories"),
    Chapter(11, 55, "Viśvarūpa Darśana Yoga", "The cosmic form"),
    Chapter(12, 20, "Bhakti Yoga", "The yoga of devotion"),
    Chapter(13, 35, "Kṣetra Kṣetrajña Vibhāga Yoga", "The field and the knower of the field"),
    Chapter(14, 27, "Guṇa Traya Vibhāga Yoga", "The three qualities of nature"),
    Chapter(15, 20, "Puruṣottama Yoga", "The supreme person"),
    Chapter(16, 24, "Daivāsura Sampad Vibhāga Yoga", "Divine and undivine natures"),
    Chapter(17, 28, "Śraddhā Traya Vibhāga Yoga", "The three kinds of faith"),
    Chapter(18, 78, "Mokṣa Sannyāsa Yoga", "Liberation through renunciation"),
)

TOTAL_VERSES = sum(chapter.verses for chapter in CHAPTERS)
