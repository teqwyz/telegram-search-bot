
    if detected:
        description = "🧠 Похоже, это запрос по теме: " + ", ".join(detected)
    else:
        description = "🧠 Тему запроса определить не удалось — вот обычный поиск:"

    await update.message.reply_text(
        f"{description}\n\n🔍 Запрос: {query}",
        reply_markup=build_search_keyboard(query, detected),
        disable_web_page_preview=True,
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print("BOT ERROR:", repr(context.error))


# =====================
# START BOT
# =====================
def run():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN отсутствует")

    threading.Thread(target=run_flask, daemon=True).start()

    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message)
    )
    application.add_error_handler(error_handler)

    print("Smart Search Bot 3.0 STARTED")
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    run()
