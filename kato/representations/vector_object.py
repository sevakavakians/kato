from hashlib import sha1

try:
    import numpy as np
    # Verify numpy is properly loaded
    if not hasattr(np, 'array'):
        # If numpy is not properly installed, create fallback
        raise ImportError("NumPy not properly installed")
except ImportError:
    # Create a simple mock for testing
    class np:
        @staticmethod
        def array(x):
            return x
        @staticmethod
        def dot(a, b):
            if hasattr(b, 'transpose'):
                b = b.transpose()
            return sum(x * y for x, y in zip(a, b, strict=False))
        @staticmethod
        def sqrt(x):
            return x ** 0.5
        @staticmethod
        def transpose(x):
            return x
        @staticmethod
        def any(x):
            return any(x)
        @staticmethod
        def signbit(x):
            return x < 0


def vector_name(vector) -> str:
    """The content-addressed name of a vector: 'VCTR|' + SHA1 of its shape and
    its values as little-endian float64.

    Exact: any two vectors that differ in any value or in shape get different
    names, and the same values give the same name whatever their input type
    (int or float, list or array). The name used to be the SHA1 of
    str(array), which numpy prints with 8 significant digits and abbreviates
    ('...') beyond 1000 values, so distinct vectors shared a name, while
    [1, 0] and [1.0, 0.0] did not.
    """
    array = np.asarray(vector, dtype='<f8')
    digest = sha1(usedforsecurity=False)
    digest.update(repr(tuple(array.shape)).encode('ascii'))
    digest.update(array.tobytes())
    return f"VCTR|{digest.hexdigest()}"


class VectorObject:

    def __init__(self, vector):
        self.vector = vector
        self.vector_length = np.sqrt(np.dot(self.vector, self.vector.transpose() if hasattr(self.vector, 'transpose') else self.vector))   # vector_length used for heuristics
        self.name = vector_name(self.vector)
        self.vector_hash = self.name[len("VCTR|"):]
        self.summands: set[str] = set()
        return

    def __lt__(self, other):
        return bool(isinstance(other, VectorObject) and self.vector_length < other.vector_length)

    def __gt__(self, other):
        return bool(isinstance(other, VectorObject) and self.vector_length > other.vector_length)

    def __eq__(self, other):
        # Same values and shape <=> same content-addressed name.
        return isinstance(other, VectorObject) and self.name == other.name

    def eqHS(self, other):
        return self.vector == other.vector

    def __repr__(self):
        return self.name

    def __len__(self):
        return len(self.vector)

    def __getitem__(self, i):
        return self.vector[i]

    def __hash__(self):
        return hash(self.name)

    def __bool__(self):
        return not self.isNull()

    def __abs__(self):
        return VectorObject(abs(self.vector))

    def __mul__(self, m):
        if isinstance(m, VectorObject):
            return VectorObject(np.multiply(self.vector, m.vector))
        else:
            return VectorObject(np.multiply(self.vector, m))

    def __add__(self, other):
        new_vec = self.vector + other.vector
        vector = VectorObject(new_vec)
        # The names of the vectors summed into this one.
        vector.summands = {self.name, other.name}
        return vector

    def __sub__(self, other):
        new_vec = self.vector - other.vector
        vector = VectorObject(new_vec)
        return vector

    def isNull(self):
        # This works when using DVC since all values must be positive.
        return self.vector_length == 0

    def isLessThanZero(self):
        "Return True if any value is less than zero."
        return any(np.signbit(self.vector))

    def transpose(self):
        return np.transpose(np.array([self.vector]))

    #===========================================================================
    # # numpy arrays must be encoded and decoded as strings
    # # must be a copy because it can't be serialized in the current state
    # def __getstate__(self):
    #     newone = copy.copy(self)
    #     newone.vector = newone.vector.dumps().encode("base64")
    #     return newone.__dict__
    #
    # def __setstate__(self, dict):
    #     self.__dict__ = dict
    #     self.vector = np.loads(self.vector.decode("base64"))
    #     return
    #===========================================================================
