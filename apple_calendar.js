// JXA bridge for macOS Calendar. Reads events only; never creates or edits them.
function run(argv) {
  const calendar = Application('Calendar');
  const start = new Date(argv[0]);
  const end = new Date(argv[1]);
  const output = [];
  calendar.calendars().forEach(function (source) {
    const sourceName = source.name();
    const matches = source.events.whose({
      startDate: { _lessThan: end },
      endDate: { _greaterThan: start }
    })();
    matches.forEach(function (event) {
      output.push({
        id: String(event.uid()),
        title: String(event.summary()),
        start: event.startDate().toISOString(),
        end: event.endDate().toISOString(),
        calendar: sourceName
      });
    });
  });
  return JSON.stringify(output);
}
