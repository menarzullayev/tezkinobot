# Tezkino Constitution

Agentlar ham, odamlar ham bu qoidalarga bo'ysunadi. O'zgartirish faqat ADR orqali.

1. Business logic faqat `core/` da yashaydi.
2. Takrorlangan model yo'q — bitta manba.
3. API to'g'ridan-to'g'ri DB'ga tegmaydi (query qatlami orqali).
4. Har migration reversible.
5. Streaming hech qachon auth'ni chetlab o'tmaydi.
6. Public API uchun testlar majburiy.
7. Repo'da sirlar yo'q.
8. ADR'siz breaking API o'zgarishi yo'q.
