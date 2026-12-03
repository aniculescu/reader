-- Pandoc's DOCX writer drops empty list items. Scanned masters can have a
-- printed item marker on a line of its own. Give the item a paragraph so its
-- number (including a non-default start or delimiter) survives in Word.
local function keep_empty_items(list)
  for index, item in ipairs(list.content) do
    if #item == 0 then
      list.content[index] = {pandoc.Plain({pandoc.Str("\u{00a0}")})}
    end
  end
  return list
end

return {{OrderedList = keep_empty_items, BulletList = keep_empty_items}}
