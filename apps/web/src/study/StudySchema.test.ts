import { expect, expectTypeOf, it } from "vitest";
import schema from "./studySchema.json";
import type { Plan, Allocation, Entry, Item } from "./types";
import type { Answer, Attempt } from "./attemptTypes";

it("keeps client fields within the plan and attempt schemas", () => {
  expectTypeOf<keyof Plan>().toExtend<keyof typeof schema.TodayView>();
  expectTypeOf<keyof Allocation>().toExtend<keyof typeof schema.CourseToday>();
  expectTypeOf<keyof Entry>().toExtend<keyof typeof schema.EntryView>();
  expectTypeOf<keyof Allocation["uncovered"][number]>().toExtend<
    keyof typeof schema.UncoveredTopic
  >();
  expectTypeOf<keyof Attempt>().toExtend<keyof typeof schema.AttemptView>();
  expectTypeOf<keyof Item>().toExtend<keyof typeof schema.ItemView>();
  expectTypeOf<keyof Answer>().toExtend<keyof typeof schema.AnswerView>();
  expect(schema.ItemView.asks_working).toBe("boolean");
  expect(schema.UncoveredTopic.exam_weight).toBe("number");
  expect(schema.AttemptView.item).toBe("#/$defs/ItemView");
  expect(schema.AnswerView.markdown).toBe("string");
});
