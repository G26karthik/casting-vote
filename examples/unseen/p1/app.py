class Gradebook:
    def __init__(self):
        self.assignments = []
        self.scores = {}

    def add_student(self, name):
        if name in self.scores:
            raise ValueError("student already added")
        self.scores[name] = {}

    def add_assignment(self, title):
        if title in self.assignments:
            raise ValueError("assignment already added")
        self.assignments.append(title)

    def record(self, student, title, score):
        if title not in self.assignments:
            raise KeyError(title)
        if not 0 <= score <= 100:
            raise ValueError("score out of range")
        self.scores[student][title] = score

    def average(self, student):
        marks = [self.scores[student].get(title, 0) for title in self.assignments]
        if not marks:
            return None
        if len(marks) > 1:
            marks.remove(min(marks))
        return round(sum(marks) / len(marks), 1)

    def class_average(self):
        averages = [a for a in map(self.average, self.scores) if a is not None]
        if not averages:
            return None
        return round(sum(averages) / len(averages), 1)
