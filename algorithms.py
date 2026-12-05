#Sorting algo
def merge_sort(items, key):
    """Recursive, stable, O(n log n)."""
    if len(items) <= 1:
        return list(items)
    middle = len(items) // 2
    left = merge_sort(items[:middle], key)
    right = merge_sort(items[middle:], key)
    return _merge(left, right, key)


def _merge(left, right, key):
    merged, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        if key(left[i]) <= key(right[j]):      # <= keeps the sort stable
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged


def quick_sort(items, key):
    """Recursive, average O(n log n) (middle element as pivot)."""
    if len(items) <= 1:
        return list(items)
    pivot = key(items[len(items) // 2])
    smaller = [x for x in items if key(x) < pivot]
    equal = [x for x in items if key(x) == pivot]
    larger = [x for x in items if key(x) > pivot]
    return quick_sort(smaller, key) + equal + quick_sort(larger, key)


def selection_sort(items, key):
    """Iterative, O(n^2) - included for comparison."""
    result = list(items)
    for i in range(len(result)):
        smallest = i
        for j in range(i + 1, len(result)):
            if key(result[j]) < key(result[smallest]):
                smallest = j
        result[i], result[smallest] = result[smallest], result[i]
    return result


SORT_ALGORITHMS = {
    "MergeSort": ("merge sort", merge_sort),
    "QuickSort": ("quick sort", quick_sort),
    "SelectionSort": ("selection sort", selection_sort),
}



# Searching algo

def linear_search(items, target, key):
    """O(n): check every item until key(item) == target."""
    for item in items:
        if key(item) == target:
            return item
    return None


def binary_search(sorted_items, target, key, low=0, high=None):
    """Recursive O(log n) search. `sorted_items` MUST be sorted by `key`."""
    if high is None:
        high = len(sorted_items) - 1
    if low > high:                       # base case: not found
        return None
    middle = (low + high) // 2
    middle_key = key(sorted_items[middle])
    if middle_key == target:             # base case: found
        return sorted_items[middle]
    if target < middle_key:
        return binary_search(sorted_items, target, key, low, middle - 1)
    return binary_search(sorted_items, target, key, middle + 1, high)
