# User guide

The interface is in Uzbek; the English meaning of each button is given in brackets.
Screenshots are in [`docs/screenshots/`](../screenshots/).

## Roles

| Role | Can do |
|---|---|
| **Manager** (*boshqaruvchi*) | add and edit orders, start and finish stages, correct or remove a stage record |
| **Owner** (*egasi*) | everything a manager can, plus approve and block users, change roles and delete orders |

## Getting an account

1. On the login page press **Roʻyxatdan oʻtish** (Register).
2. Choose a login (3–30 Latin letters, digits or `_`) and a password of at least 8 characters.
3. The account stays inactive until the owner approves it. Until then, logging in shows
   *“Hisobingiz hali egasi tomonidan tasdiqlanmagan”* (your account is not approved yet).

After five wrong passwords the login form is locked for ten minutes.

## Recording an order

1. On the main page press **+ Yangi buyurtma** (New order).
2. Enter the workshop's own **order number**. Do not enter the client's name.
3. Tap the **box type** and the **quantity**. The stages of that box type appear on the right
   at once. For colour and micro boxes the form also asks **Laminatsiya yoki lak?**
   (lamination or lacquer: none, lamination or lacquer). For box types with hand gluing it asks
   whether the box is glued.
4. Enter **when the order was received**, and optionally the promised date.
5. Press **Saqlash** (Save). The order page opens.

## Offset paper (colour and micro boxes)

The offset paper is ordered for every colour and micro order after the client's deposit.
Until it arrives the order page shows a yellow card **Ofset qogʻozi kutilmoqda** (waiting
for offset paper), and the order is listed on the main page.

- **Qogʻoz keldi** (Paper arrived) – the paper arrived now.
- **Boshqa vaqt** (Other time) – it arrived earlier: enter the real time.
- If this was forgotten, starting the printing asks **Ofset qogʻozi qachon keldi?**. Enter the
  time if you know it, otherwise leave it empty – the site never guesses it.
- A wrong time can be corrected in **Tahrirlash** (Edit order).

The paper time separates two waits: waiting for the paper and, after it has arrived,
waiting for a free machine. Both are used in the analysis.

## Recording production stages

The order page lists the stages of this box type in workshop order.

- **Boshlash** (Start) – the stage starts now. If it started earlier, use **Boshqa vaqt**
  (Other time) and enter the real time.
- **Tugatish** (Finish) – enter the number of finished boxes (filled in with the order
  quantity), the number of defective boxes (− / + buttons) and whether 1 or 2 people worked.
  The finish time is *now*; open **Oʻzgartirish** to enter the real time.
- **Kleyval + press** is one step: the glue roller and the press run together with the same
  crew, so one Start and one Finish record both.
- Drying starts by itself when offset printing is finished. Press **Quridi** (Dry) when the
  print is dry.
- Colour and micro orders wait for their printing paper before printing starts; nothing has to
  be recorded for that, the waiting time is the time until the first stage starts.
- When the last stage is finished, the order becomes **Tayyor** (Completed) automatically.

Mistakes:

- **Tahrirlash** (Edit) on a finished stage changes its times or counts.
- **Oʻchirish / Bekor qilish** (Delete / Cancel) removes a stage record so it can be entered again.
  If the order was completed, it is reopened.

## Editing and deleting orders

- **Buyurtmani tahrirlash** (Edit order) changes the number, quantity or times.
  Box type and finishing are locked once a stage has been recorded, because they decide the stages.
- **Buyurtmani oʻchirish** (Delete order) – owner only – removes the order and all its stages
  after a confirmation.

## Managing users (owner)

**Foydalanuvchilar** (Users) in the top bar lists every account:

- **Tasdiqlash** (Approve) a new registration, **Bloklash** (Block) an account;
- **Egasi qilish / Boshqaruvchi qilish** – make someone owner or manager.

An owner cannot block or demote their own account, so the workshop can never be left without an owner.
